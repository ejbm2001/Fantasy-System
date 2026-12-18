"""Immutable prediction ledger and calibration metrics for D.N.A.

Pure deterministic logic: callers must persist append-only records in an
authorized durable store. This module never edits a forecast after issuance.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from math import isfinite, log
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


def build_calibration_report(
    forecasts: tuple[ForecastRecord, ...],
    outcomes: tuple[OutcomeObservation, ...],
    *,
    as_of: str,
    bins: int = 10,
) -> dict:
    """Score immutable, pre-issued forecasts against sourced outcomes."""
    _aware(as_of, "as_of")
    if not 2 <= bins <= 20:
        raise ValueError("bins must be between 2 and 20.")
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
            calibration_bins.append({
                "lower_bound": round(low, 3), "upper_bound": round(high, 3),
                "count": len(group),
                "mean_predicted_probability": round(sum(x[0] for x in group) / len(group), 4),
                "observed_frequency": round(sum(x[1] for x in group) / len(group), 4),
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
        "by_category": by_category,
        "scored_forecasts": scored,
        "guardrails": [
            "Forecast records are immutable and must be persisted append-only by the caller.",
            "Only sourced, verified outcomes are scored.",
            "Unknown, duplicate, future-dated and orphan outcomes are not scored.",
            "Binary probabilities are evaluated with Brier score and log loss; numeric forecasts with MAE and signed error.",
            "Calibration bins are descriptive; small samples must not be treated as reliable calibration.",
            "No model weights or provider reliability scores are changed by this report.",
            "Issue forecasts before the event cutoff; never backfill a prediction as if it were pre-event.",
        ],
        "limitations": [
            "This module computes metrics but does not provide durable storage, automated game-result ingestion or model retraining.",
            "Sample-size thresholds, temporal validation and model-version governance are required before calibration affects decisions.",
        ],
    }
