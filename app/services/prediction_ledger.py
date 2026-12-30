"""Pre-kickoff prediction capture, one-time outcome scoring, and accuracy metrics."""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Iterable, Mapping
from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.predictions import PredictionOutcomeRow, PredictionRow


def _require_aware(value: datetime, field: str) -> None:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{field} must include a timezone")


def _finite(value: float, field: str) -> float:
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"{field} must be finite")
    return number


def prediction_digest(payload: Mapping) -> str:
    """Stable SHA-256 digest of the forecast payload as recorded at issue time."""
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def record_prediction(
    session: Session,
    *,
    owner_id: str,
    prediction_key: str,
    season: int,
    week: int,
    season_type: str = "REG",
    subject_type: str,
    subject_id: str,
    prediction_type: str,
    predicted_value: float,
    scoring_format: str | None = None,
    model_version: str,
    evidence_snapshot: Mapping,
    issued_at: datetime,
    lock_at: datetime,
    kickoff_at: datetime,
    league_id: str | None = None,
    position: str | None = None,
    confidence: float | None = None,
) -> PredictionRow:
    """Insert a forecast snapshot; there is intentionally no forecast update API."""
    for field, value in (
        ("issued_at", issued_at),
        ("lock_at", lock_at),
        ("kickoff_at", kickoff_at),
    ):
        _require_aware(value, field)
    if not issued_at < kickoff_at:
        raise ValueError("prediction must be issued before kickoff")
    if not issued_at <= lock_at <= kickoff_at:
        raise ValueError("lock_at must be between issue time and kickoff")
    season_type = season_type.upper()
    if season_type not in {"REG", "POST"}:
        raise ValueError("season_type must be REG or POST")
    if not owner_id or not prediction_key or not subject_id or not model_version:
        raise ValueError("owner, prediction key, subject and model version are required")
    predicted = _finite(predicted_value, "predicted_value")
    confidence_value = None if confidence is None else _finite(confidence, "confidence")
    if confidence_value is not None and not 0 <= confidence_value <= 1:
        raise ValueError("confidence must be between 0 and 1")
    scoring_format = scoring_format.lower() if scoring_format else None
    snapshot = dict(evidence_snapshot)
    digest_payload = {
        "owner_id": owner_id,
        "prediction_key": prediction_key,
        "league_id": league_id,
        "season": season,
        "week": week,
        "season_type": season_type,
        "subject_type": subject_type,
        "subject_id": subject_id,
        "position": position,
        "prediction_type": prediction_type,
        "scoring_format": scoring_format,
        "predicted_value": predicted,
        "confidence": confidence_value,
        "model_version": model_version,
        "evidence_snapshot": snapshot,
        "issued_at": issued_at.isoformat(),
        "lock_at": lock_at.isoformat(),
        "kickoff_at": kickoff_at.isoformat(),
    }
    row = PredictionRow(
        id=str(uuid4()),
        owner_id=owner_id,
        prediction_key=prediction_key,
        league_id=league_id,
        season=season,
        week=week,
        season_type=season_type,
        subject_type=subject_type,
        subject_id=subject_id,
        position=position,
        prediction_type=prediction_type,
        scoring_format=scoring_format,
        predicted_value=predicted,
        confidence=confidence_value,
        model_version=model_version,
        evidence_snapshot=snapshot,
        prediction_digest=prediction_digest(digest_payload),
        issued_at=issued_at,
        lock_at=lock_at,
        kickoff_at=kickoff_at,
    )
    session.add(row)
    session.flush()
    return row


def record_outcome(
    session: Session,
    *,
    owner_id: str,
    prediction_id: str,
    actual_value: float,
    actual_source: str,
    source_record_id: str,
    retrieved_at: datetime,
    scored_at: datetime,
) -> PredictionOutcomeRow:
    """Attach one source-attributed result without modifying the original forecast."""
    _require_aware(retrieved_at, "retrieved_at")
    _require_aware(scored_at, "scored_at")
    prediction = session.scalar(
        select(PredictionRow).where(
            PredictionRow.id == prediction_id,
            PredictionRow.owner_id == owner_id,
        )
    )
    if prediction is None:
        raise ValueError("prediction does not exist")
    # SQLite drops timezone metadata for DateTime columns. Treat naive values
    # loaded from this database as UTC before comparing with aware provider times.
    kickoff_at = prediction.kickoff_at
    if kickoff_at.tzinfo is None or kickoff_at.utcoffset() is None:
        kickoff_at = kickoff_at.replace(tzinfo=UTC)
    else:
        kickoff_at = kickoff_at.astimezone(UTC)
    if retrieved_at.astimezone(UTC) < kickoff_at:
        raise ValueError("actual result cannot be retrieved before kickoff")
    if scored_at < retrieved_at:
        raise ValueError("scored_at cannot precede retrieved_at")
    if not actual_source or not source_record_id:
        raise ValueError("actual source and source record ID are required")
    if session.scalar(
        select(PredictionOutcomeRow.id).where(PredictionOutcomeRow.prediction_id == prediction_id)
    ):
        raise ValueError("prediction already has an outcome; outcomes are immutable")
    outcome = PredictionOutcomeRow(
        id=str(uuid4()),
        prediction_id=prediction_id,
        actual_value=_finite(actual_value, "actual_value"),
        actual_source=actual_source,
        source_record_id=source_record_id,
        retrieved_at=retrieved_at,
        scored_at=scored_at,
    )
    session.add(outcome)
    session.flush()
    return outcome


def projection_accuracy(pairs: Iterable[tuple[float, float]]) -> dict[str, float | int | None]:
    """Return MAE and RMSE for (predicted, actual) pairs; empty input is explicitly unscored."""
    errors = []
    for predicted, actual in pairs:
        error = _finite(predicted, "predicted_value") - _finite(actual, "actual_value")
        errors.append(error)
    if not errors:
        return {"count": 0, "mae": None, "rmse": None}
    mae = sum(abs(error) for error in errors) / len(errors)
    rmse = math.sqrt(sum(error * error for error in errors) / len(errors))
    return {"count": len(errors), "mae": mae, "rmse": rmse}
