"""Immutable prediction ledger and calibration metrics for D.N.A.

Pure deterministic logic: callers must persist append-only records in an
authorized durable store. This module never edits a forecast after issuance.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from math import ceil, isfinite, log, sqrt
from typing import Literal

ForecastKind = Literal["binary", "numeric"]
OutcomeStatus = Literal["verified", "unknown"]


def _aware(value: str, field: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError(f"{field} must include a timezone.")
    return parsed


@dataclass(frozen=True)
class ForecastRecord:
    forecast_id: str
    issued_at: str
    subject_id: str
    subject_name: str
    category: str
    forecast_kind: ForecastKind
    event_description: str
    probability: float | None = None
    predicted_value: float | None = None
    unit: str | None = None
    horizon: str | None = None
    decision_id: str | None = None
    model_version: str = "unversioned"
    evidence_snapshot_id: str | None = None

    def validate(self) -> None:
        required = (self.forecast_id, self.subject_id, self.subject_name,
                    self.category, self.event_description, self.model_version)
        if any(not value.strip() for value in required):
            raise ValueError("Forecast identity, category, event and model version are required.")
        _aware(self.issued_at, "issued_at")
        if self.forecast_kind == "binary":
            if (
                self.probability is None
                or not isfinite(float(self.probability))
                or not 0 <= self.probability <= 1
            ):
                raise ValueError("Binary forecasts require a finite probability between 0 and 1.")
            if self.predicted_value is not None:
                raise ValueError("Binary forecasts cannot include predicted_value.")
        elif self.forecast_kind == "numeric":
            if self.predicted_value is None or not isfinite(float(self.predicted_value)):
                raise ValueError("Numeric forecasts require a finite predicted_value.")
            if self.probability is not None:
                raise ValueError("Numeric forecasts cannot include probability.")
        else:
            raise ValueError("Unsupported forecast_kind.")


@dataclass(frozen=True)
class OutcomeObservation:
    outcome_id: str
    forecast_id: str
    observed_at: str
    status: OutcomeStatus
    source: str | None = None
    actual_binary: bool | None = None
    actual_value: float | None = None
    unit: str | None = None

    def validate(self, forecast: ForecastRecord) -> None:
        if not self.outcome_id.strip() or self.forecast_id != forecast.forecast_id:
            raise ValueError("Outcome identity must reference its forecast.")
        observed_at = _aware(self.observed_at, "observed_at")
        issued_at = _aware(forecast.issued_at, "issued_at")
        if observed_at < issued_at:
            raise ValueError("Outcome cannot be observed before its forecast was issued.")
        if self.status not in ("verified", "unknown"):
            raise ValueError("Unsupported outcome status.")
        if self.status == "verified" and not self.source:
            raise ValueError("Verified outcomes require a source.")
        if self.status == "unknown":
            if self.actual_binary is not None or self.actual_value is not None:
                raise ValueError("Unknown outcomes cannot contain actual values.")
            return
        if forecast.forecast_kind == "binary":
            if not isinstance(self.actual_binary, bool) or self.actual_value is not None:
                raise ValueError("Verified binary outcomes require only a boolean actual_binary.")
        elif (
            self.actual_value is None
            or not isfinite(float(self.actual_value))
            or self.actual_binary is not None
        ):
            raise ValueError("Verified numeric outcomes require a finite actual_value only.")
        if forecast.unit is not None and forecast.unit != self.unit:
            raise ValueError("Forecast and outcome units must match exactly.")



def _chronological_holdout_report(
    rows: list[tuple[datetime, float, int, str]],
    *,
    bins: int,
    minimum_binary_sample: int,
) -> dict:
    ordered = sorted(rows, key=lambda row: (row[0], row[3]))
    count = len(ordered)
    empty = {
        "status": "insufficient_temporal_sample",
        "method": "chronological_last_30_percent_holdout",
        "training_count": 0,
        "holdout_count": 0,
        "holdout_started_at": None,
        "brier_score": None,
        "log_loss": None,
        "calibration_bins": [],
    }
    if count < minimum_binary_sample:
        return empty
    holdout_count = max(30, ceil(count * 0.30))
    training_count = count - holdout_count
    if training_count < 30:
        return empty
    holdout = ordered[training_count:]
    holdout_n = len(holdout)
    holdout_brier = sum((p - actual) ** 2 for _, p, actual, _ in holdout) / holdout_n
    holdout_log_loss = sum(
        -(
            actual * log(min(max(p, 1e-15), 1 - 1e-15))
            + (1 - actual) * log(1 - min(max(p, 1e-15), 1 - 1e-15))
        )
        for _, p, actual, _ in holdout
    ) / holdout_n
    holdout_bins = []
    for index in range(bins):
        low, high = index / bins, (index + 1) / bins
        group = [
            row for row in holdout
            if low <= row[1] < high or (index == bins - 1 and row[1] == 1)
        ]
        if not group:
            continue
        n = len(group)
        observed = sum(row[2] for row in group) / n
        z = 1.96
        denominator = 1 + z * z / n
        center = (observed + z * z / (2 * n)) / denominator
        margin = z * sqrt(
            observed * (1 - observed) / n + z * z / (4 * n * n)
        ) / denominator
        holdout_bins.append({
            "lower_bound": round(low, 3),
            "upper_bound": round(high, 3),
            "count": n,
            "mean_predicted_probability": round(
                sum(row[1] for row in group) / n, 4
            ),
            "observed_frequency": round(observed, 4),
            "observed_frequency_wilson_95_ci": [
                round(max(0.0, center - margin), 4),
                round(min(1.0, center + margin), 4),
            ],
        })
    return {
        "status": "evaluated_descriptive_only",
        "method": "chronological_last_30_percent_holdout",
        "training_count": training_count,
        "holdout_count": holdout_n,
        "holdout_started_at": holdout[0][0].isoformat(),
        "brier_score": round(holdout_brier, 6),
        "log_loss": round(holdout_log_loss, 6),
        "calibration_bins": holdout_bins,
        "note": (
            "Holdout rows were ordered by forecast issue time and excluded from "
            "the earlier training period; this report does not train or adjust a model."
        ),
    }


def build_calibration_report(
    forecasts: tuple[ForecastRecord, ...],
    outcomes: tuple[OutcomeObservation, ...],
    *,
    as_of: str,
    bins: int = 10,
    minimum_binary_sample: int = 100,
) -> dict:
    """Score immutable, pre-issued forecasts against sourced outcomes."""
    _aware(as_of, "as_of")
    if not 2 <= bins <= 20:
        raise ValueError("bins must be between 2 and 20.")
    if isinstance(minimum_binary_sample, bool) or minimum_binary_sample < 30:
        raise ValueError("minimum_binary_sample must be at least 30.")
    forecast_map: dict[str, ForecastRecord] = {}
    for forecast in forecasts:
        forecast.validate()
        if forecast.forecast_id in forecast_map:
            raise ValueError("Forecast IDs must be unique; ledger entries are immutable.")
        forecast_map[forecast.forecast_id] = forecast

    outcome_ids: set[str] = set()
    resolved: dict[str, OutcomeObservation] = {}
    rejected: list[dict] = []
    for outcome in outcomes:
        forecast = forecast_map.get(outcome.forecast_id)
        if forecast is None:
            rejected.append({"outcome_id": outcome.outcome_id, "reason": "unknown_forecast"})
            continue
        outcome.validate(forecast)
        if outcome.outcome_id in outcome_ids:
            rejected.append({"outcome_id": outcome.outcome_id, "reason": "duplicate_outcome_id"})
            continue
        outcome_ids.add(outcome.outcome_id)
        if outcome.forecast_id in resolved:
            rejected.append({"outcome_id": outcome.outcome_id, "reason": "forecast_already_resolved"})
            continue
        if outcome.status == "unknown":
            continue
        if _aware(outcome.observed_at, "observed_at") > _aware(as_of, "as_of"):
            rejected.append({"outcome_id": outcome.outcome_id, "reason": "future_outcome"})
            continue
        resolved[outcome.forecast_id] = outcome

    scored: list[dict] = []
    binary_rows: list[tuple[float, int, str, str]] = []
    chronological_rows: list[tuple[datetime, str, float, int, str]] = []
    numeric_errors: list[tuple[float, str, str]] = []
    for forecast_id, outcome in resolved.items():
        forecast = forecast_map[forecast_id]
        if forecast.forecast_kind == "binary":
            actual = 1 if outcome.actual_binary else 0
            probability = float(forecast.probability)
            brier = (probability - actual) ** 2
            clipped = min(max(probability, 1e-15), 1 - 1e-15)
            log_loss = -(actual * log(clipped) + (1 - actual) * log(1 - clipped))
            binary_rows.append((probability, actual, forecast.category, forecast_id))
            chronological_rows.append((
                _aware(forecast.issued_at, "issued_at"),
                forecast.model_version,
                probability,
                actual,
                forecast_id,
            ))
            scored.append({"forecast_id": forecast_id, "kind": "binary",
                           "actual": bool(actual), "brier_score": round(brier, 6),
                           "log_loss": round(log_loss, 6)})
        else:
            error = float(forecast.predicted_value) - float(outcome.actual_value)
            numeric_errors.append((error, forecast.category, forecast_id))
            scored.append({"forecast_id": forecast_id, "kind": "numeric",
                           "predicted": forecast.predicted_value,
                           "actual": outcome.actual_value, "error": round(error, 6),
                           "absolute_error": round(abs(error), 6)})

    calibration_bins = []
    for index in range(bins):
        low, high = index / bins, (index + 1) / bins
        group = [row for row in binary_rows
                 if low <= row[0] < high or (index == bins - 1 and row[0] == 1)]
        if group:
            n = len(group)
            observed = sum(x[1] for x in group) / n
            # 95% Wilson interval avoids misleading normal intervals for small bins.
            z = 1.96
            denominator = 1 + z * z / n
            center = (observed + z * z / (2 * n)) / denominator
            margin = z * sqrt(observed * (1 - observed) / n + z * z / (4 * n * n)) / denominator
            calibration_bins.append({
                "lower_bound": round(low, 3), "upper_bound": round(high, 3),
                "count": n,
                "mean_predicted_probability": round(sum(x[0] for x in group) / n, 4),
                "observed_frequency": round(observed, 4),
                "observed_frequency_wilson_95_ci": [
                    round(max(0.0, center - margin), 4),
                    round(min(1.0, center + margin), 4),
                ],
                "descriptive_only": True,
            })

    by_category: dict[str, dict] = {}
    categories = sorted({row[2] for row in binary_rows} | {row[1] for row in numeric_errors})
    for category in categories:
        b = [row for row in binary_rows if row[2] == category]
        n = [row for row in numeric_errors if row[1] == category]
        by_category[category] = {
            "binary_count": len(b),
            "brier_score": round(sum((p-y)**2 for p,y,_,_ in b)/len(b), 6) if b else None,
            "numeric_count": len(n),
            "numeric_mae": round(sum(abs(e) for e,_,_ in n)/len(n), 6) if n else None,
        }

    count = len(binary_rows)
    rows_by_model: dict[str, list[tuple[datetime, float, int, str]]] = {}
    for issued_at, model_version, probability, actual, forecast_id in chronological_rows:
        rows_by_model.setdefault(model_version, []).append(
            (issued_at, probability, actual, forecast_id)
        )
    by_model_version = {}
    for model_version, rows in sorted(rows_by_model.items()):
        metrics = [
            row for row in binary_rows
            if forecast_map[row[3]].model_version == model_version
        ]
        model_count = len(metrics)
        model_brier = (
            sum((probability - actual) ** 2 for probability, actual, _, _ in metrics)
            / model_count
            if model_count else None
        )
        model_log_loss = (
            sum(
                -(
                    actual * log(min(max(probability, 1e-15), 1 - 1e-15))
                    + (1 - actual) * log(1 - min(max(probability, 1e-15), 1 - 1e-15))
                )
                for probability, actual, _, _ in metrics
            ) / model_count
            if model_count else None
        )
        temporal = _chronological_holdout_report(
            rows,
            bins=bins,
            minimum_binary_sample=minimum_binary_sample,
        )
        by_model_version[model_version] = {
            "binary_count": model_count,
            "brier_score": round(model_brier, 6) if model_brier is not None else None,
            "log_loss": round(model_log_loss, 6) if model_log_loss is not None else None,
            "chronological_validation": temporal,
        }

    temporal_statuses = {
        item["chronological_validation"]["status"]
        for item in by_model_version.values()
    }
    all_versions_meet_minimum = bool(by_model_version) and all(
        item["binary_count"] >= minimum_binary_sample
        for item in by_model_version.values()
    )
    all_versions_temporally_evaluated = bool(by_model_version) and temporal_statuses == {
        "evaluated_descriptive_only"
    }
    if len(by_model_version) == 1:
        chronological_report = next(iter(by_model_version.values()))["chronological_validation"]
        chronological_report = {
            **chronological_report,
            "model_version": next(iter(by_model_version)),
        }
    else:
        chronological_report = {
            "status": (
                "all_model_versions_evaluated_separately"
                if all_versions_temporally_evaluated
                else "per_model_version_temporal_validation_required"
            ),
            "method": "per_model_version_chronological_last_30_percent_holdout",
            "training_count": sum(
                item["chronological_validation"]["training_count"]
                for item in by_model_version.values()
            ),
            "holdout_count": sum(
                item["chronological_validation"]["holdout_count"]
                for item in by_model_version.values()
            ),
            "holdout_started_at": None,
            "brier_score": None,
            "log_loss": None,
            "calibration_bins": [],
            "by_model_version": by_model_version,
            "note": "Model versions are evaluated independently; aggregate metrics are not pooled across versions.",
        }
    if not by_model_version:
        chronological_status = "insufficient_temporal_sample"
    elif all_versions_temporally_evaluated:
        chronological_status = (
            "evaluated_descriptive_only"
            if len(by_model_version) == 1
            else "all_model_versions_evaluated_separately"
        )
    else:
        chronological_status = "insufficient_temporal_sample"
    return {
        "as_of": as_of,
        "forecast_count": len(forecasts),
        "resolved_count": len(scored),
        "unresolved_forecast_ids": sorted(set(forecast_map) - set(resolved)),
        "rejected_outcomes": rejected,
        "binary_metrics": {
            "count": count,
            "brier_score": round(sum((p-y)**2 for p,y,_,_ in binary_rows)/count, 6) if count else None,
            "log_loss": round(sum(-(y*log(min(max(p,1e-15),1-1e-15)) +
                                      (1-y)*log(1-min(max(p,1e-15),1-1e-15)))
                                  for p,y,_,_ in binary_rows)/count, 6) if count else None,
        },
        "numeric_metrics": {
            "count": len(numeric_errors),
            "mae": round(sum(abs(e) for e,_,_ in numeric_errors)/len(numeric_errors), 6)
                   if numeric_errors else None,
            "mean_error": round(sum(e for e,_,_ in numeric_errors)/len(numeric_errors), 6)
                          if numeric_errors else None,
        },
        "calibration_bins": calibration_bins,
        "calibration_readiness": {
            "status": (
                "insufficient_sample"
                if count < minimum_binary_sample
                else (
                    "insufficient_per_model_version_sample"
                    if not all_versions_meet_minimum
                    else (
                        "sample_threshold_met_temporal_validation_required"
                        if not all_versions_temporally_evaluated
                        else (
                            "temporal_holdout_evaluated_descriptive_only"
                            if len(by_model_version) == 1
                            else "all_model_versions_temporal_holdout_evaluated_descriptive_only"
                        )
                    )
                )
            ),
            "binary_sample_count": count,
            "minimum_binary_sample": minimum_binary_sample,
            "may_adjust_model_probabilities": False,
            "chronological_validation_status": chronological_status,
            "model_version_count": len(by_model_version),
            "binary_sample_count_by_model": {
                version: item["binary_count"] for version, item in by_model_version.items()
            },
            "reason": (
                "Minimum resolved binary sample has not been reached."
                if count < minimum_binary_sample
                else (
                    "Each model version needs the minimum resolved sample and at least 30 training plus 30 chronological holdout forecasts; versions are never pooled."
                    if not all_versions_meet_minimum or not all_versions_temporally_evaluated
                    else "Per-version temporal holdout metrics are descriptive; independent validation, slope/intercept analysis, representative samples, and model governance remain required."
                )
            ),
        },
        "chronological_validation": chronological_report,
        "by_model_version": by_model_version,
        "by_category": by_category,
        "scored_forecasts": scored,
        "guardrails": [
            "Forecast records are immutable and must be persisted append-only by the caller.",
            "Only sourced, verified outcomes are scored.",
            "Unknown, duplicate, future-dated and orphan outcomes are not scored.",
            "Binary probabilities are evaluated with Brier score and log loss; numeric forecasts with MAE and signed error.",
            "Calibration bins are descriptive and include Wilson 95% intervals; they are not calibrated probability corrections.",
            "Binary calibration readiness requires a minimum sample and still requires chronological holdout and independent validation.",
            "No model weights or provider reliability scores are changed by this report.",
            "Issue forecasts before the event cutoff; never backfill a prediction as if it were pre-event.",
        ],
        "limitations": [
            "This module computes metrics but does not provide durable storage, automated game-result ingestion or model retraining.",
            "Sample-size thresholds, temporal validation and model-version governance are required before calibration affects decisions.",
        ],
    }
