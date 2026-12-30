"""Append-only, tenant-scoped binary event forecasts and calibration diagnostics."""

from __future__ import annotations

import hashlib
import json
import math
from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.predictions import ProbabilityForecastRow, ProbabilityOutcomeRow
from dna.calibration import ForecastRecord, OutcomeObservation, build_calibration_report

EVENT_TYPES = {
    "matchup_win",
    "start_sit_win",
    "player_threshold",
    "playoff_qualification",
}


def _aware(value: datetime, field: str) -> None:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{field} must include a timezone")


def _utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def _digest(payload: dict) -> str:
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def record_probability_forecast(
    session: Session,
    *,
    owner_id: str,
    forecast_key: str,
    event_type: str,
    event_definition_version: str,
    event_description: str,
    subject_type: str,
    subject_id: str,
    probability: float,
    model_version: str,
    evidence_snapshot: dict,
    issued_at: datetime,
    lock_at: datetime,
    event_cutoff_at: datetime,
    league_id: str | None = None,
    season: int | None = None,
    week: int | None = None,
    season_type: str | None = None,
) -> ProbabilityForecastRow:
    """Persist an explicit event probability; never derive it from confidence."""
    for name, value in (("issued_at", issued_at), ("lock_at", lock_at),
                        ("event_cutoff_at", event_cutoff_at)):
        _aware(value, name)
    if not owner_id or not forecast_key or not subject_id or not model_version:
        raise ValueError("owner, forecast key, subject and model version are required")
    if event_type not in EVENT_TYPES:
        raise ValueError("unsupported event_type")
    if not event_definition_version or not event_description.strip():
        raise ValueError("event definition version and description are required")
    probability = float(probability)
    if not math.isfinite(probability) or not 0 <= probability <= 1:
        raise ValueError("probability must be finite and between 0 and 1")
    if not issued_at < lock_at <= event_cutoff_at:
        raise ValueError("forecast must be issued before lock and event cutoff")
    season_type = season_type.upper() if season_type else None
    if season_type is not None and season_type not in {"REG", "POST"}:
        raise ValueError("season_type must be REG or POST")
    if (season is None) != (week is None):
        raise ValueError("season and week must be supplied together")
    if season is not None and (season < 2000 or season > 2100 or week < 1 or week > 22):
        raise ValueError("season or week is outside the supported range")

    snapshot = dict(evidence_snapshot)
    digest_payload = {
        "owner_id": owner_id, "forecast_key": forecast_key, "league_id": league_id,
        "season": season, "week": week, "season_type": season_type,
        "event_type": event_type, "event_definition_version": event_definition_version,
        "event_description": event_description, "subject_type": subject_type,
        "subject_id": subject_id, "probability": probability, "model_version": model_version,
        "evidence_snapshot": snapshot, "issued_at": issued_at.isoformat(),
        "lock_at": lock_at.isoformat(), "event_cutoff_at": event_cutoff_at.isoformat(),
    }
    row = ProbabilityForecastRow(
        id=str(uuid4()), owner_id=owner_id, forecast_key=forecast_key,
        league_id=league_id, season=season, week=week, season_type=season_type,
        event_type=event_type, event_definition_version=event_definition_version,
        event_description=event_description, subject_type=subject_type, subject_id=subject_id,
        probability=probability, model_version=model_version, evidence_snapshot=snapshot,
        forecast_digest=_digest(digest_payload), issued_at=issued_at, lock_at=lock_at,
        event_cutoff_at=event_cutoff_at,
    )
    session.add(row)
    session.flush()
    return row


def record_probability_outcome(
    session: Session,
    *,
    owner_id: str,
    forecast_id: str,
    actual_outcome: bool,
    actual_source: str,
    source_record_id: str,
    finality_policy: str,
    retrieved_at: datetime,
    scored_at: datetime,
) -> ProbabilityOutcomeRow:
    """Record a verified final result from a trusted ingestion/reconciliation path."""
    _aware(retrieved_at, "retrieved_at")
    _aware(scored_at, "scored_at")
    if not isinstance(actual_outcome, bool):
        raise ValueError("actual_outcome must be a boolean")
    if not actual_source or not source_record_id or not finality_policy:
        raise ValueError("source, source record ID and finality policy are required")
    forecast = session.scalar(select(ProbabilityForecastRow).where(
        ProbabilityForecastRow.id == forecast_id,
        ProbabilityForecastRow.owner_id == owner_id,
    ))
    if forecast is None:
        raise ValueError("probability forecast does not exist for this tenant")
    cutoff = _utc(forecast.event_cutoff_at)
    if _utc(retrieved_at) < cutoff:
        raise ValueError("outcome cannot be retrieved before event cutoff")
    if _utc(scored_at) < _utc(retrieved_at):
        raise ValueError("scored_at cannot precede retrieved_at")
    if session.scalar(select(ProbabilityOutcomeRow.id).where(
        ProbabilityOutcomeRow.forecast_id == forecast_id
    )):
        raise ValueError("forecast already has an immutable outcome")
    row = ProbabilityOutcomeRow(
        id=str(uuid4()), forecast_id=forecast_id, actual_outcome=actual_outcome,
        actual_source=actual_source, source_record_id=source_record_id,
        finality_policy=finality_policy, retrieved_at=retrieved_at, scored_at=scored_at,
    )
    session.add(row)
    session.flush()
    return row


def probability_calibration_report(
    session: Session,
    *,
    owner_id: str,
    as_of: datetime | None = None,
    event_type: str,
    league_id: str | None = None,
    season: int | None = None,
    week: int | None = None,
    model_version: str | None = None,
) -> dict:
    """Return owner-isolated Brier/log-loss diagnostics; unresolved forecasts stay visible."""
    if not owner_id:
        raise ValueError("owner_id is required")
    if event_type not in EVENT_TYPES:
        raise ValueError("a supported event_type is required; event classes are never pooled")
    report_time = as_of or datetime.now(UTC)
    _aware(report_time, "as_of")
    statement = (
        select(ProbabilityForecastRow, ProbabilityOutcomeRow)
        .outerjoin(ProbabilityOutcomeRow,
                   ProbabilityOutcomeRow.forecast_id == ProbabilityForecastRow.id)
        .where(ProbabilityForecastRow.owner_id == owner_id,
               ProbabilityForecastRow.issued_at <= report_time)
    )
    for column, value in (
        (ProbabilityForecastRow.event_type, event_type),
        (ProbabilityForecastRow.league_id, league_id),
        (ProbabilityForecastRow.season, season),
        (ProbabilityForecastRow.week, week),
        (ProbabilityForecastRow.model_version, model_version),
    ):
        if value is not None:
            statement = statement.where(column == value)
    rows = session.execute(statement).all()
    forecasts, outcomes = [], []
    by_model: dict[str, list[tuple[float, int]]] = {}
    outcome_provenance = []
    for forecast, outcome in rows:
        forecasts.append(ForecastRecord(
            forecast_id=forecast.id, issued_at=_utc(forecast.issued_at).isoformat(),
            subject_id=forecast.subject_id, subject_name=forecast.subject_id,
            category=forecast.event_type, forecast_kind="binary",
            event_description=forecast.event_description, probability=forecast.probability,
            horizon=forecast.event_definition_version, model_version=forecast.model_version,
            evidence_snapshot_id=forecast.forecast_digest,
        ))
        if outcome is not None:
            outcomes.append(OutcomeObservation(
                outcome_id=outcome.id, forecast_id=forecast.id,
                observed_at=_utc(outcome.retrieved_at).isoformat(), status="verified",
                source=f"{outcome.actual_source}:{outcome.source_record_id}",
                actual_binary=outcome.actual_outcome,
            ))
            by_model.setdefault(forecast.model_version, []).append(
                (float(forecast.probability), int(outcome.actual_outcome))
            )
            outcome_provenance.append({
                "forecast_id": forecast.id,
                "outcome_id": outcome.id,
                "actual_source": outcome.actual_source,
                "source_record_id": outcome.source_record_id,
                "finality_policy": outcome.finality_policy,
                "retrieved_at": _utc(outcome.retrieved_at).isoformat(),
                "scored_at": _utc(outcome.scored_at).isoformat(),
            })
    report = build_calibration_report(
        tuple(forecasts), tuple(outcomes), as_of=_utc(report_time).isoformat()
    )
    report.update({
        "owner_id": owner_id, "event_type": event_type, "league_id": league_id,
        "season": season, "week": week, "model_version_filter": model_version,
        "source": "durable_probability_forecast_ledger",
        "calibration_status": "diagnostic_only",
        "finality_note": "Outcomes are accepted only through trusted ingestion/reconciliation code with an explicit finality policy.",
        "by_model_version": {
            version: {
                "count": len(values),
                "brier_score": round(sum((p - actual) ** 2 for p, actual in values) / len(values), 6),
                "log_loss": round(sum(
                    -(actual * math.log(min(max(p, 1e-15), 1 - 1e-15))
                      + (1 - actual) * math.log(1 - min(max(p, 1e-15), 1 - 1e-15)))
                    for p, actual in values
                ) / len(values), 6),
            }
            for version, values in sorted(by_model.items())
        },
        "outcome_provenance": outcome_provenance,
        "limitations": [
            "Event types and definitions must remain semantically consistent within a report.",
            "Unknown or disputed events remain unresolved and are not scored.",
            "Metrics do not change projections, model weights or recommendations.",
            "A calibration report is not evidence of predictive superiority without adequate, representative, time-separated samples.",
        ],
    })
    return report
