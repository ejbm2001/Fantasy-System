"""Append-only prediction ledger with deterministic evidence digests."""
from __future__ import annotations

import hashlib
import json
from datetime import datetime

from sqlalchemy import event
from sqlalchemy.orm import Session

from app.db.predictions import PredictionOutcomeRow, PredictionRow


def _canonical_digest(payload: dict) -> str:
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def record_prediction(
    session: Session,
    *,
    owner_id: str,
    prediction_key: str,
    league_id: str,
    season: int,
    week: int,
    season_type: str,
    subject_type: str,
    subject_id: str,
    position: str,
    prediction_type: str,
    scoring_format: str,
    predicted_value: float,
    confidence: float | None,
    model_version: str,
    evidence_snapshot: dict,
    issued_at: datetime,
    lock_at: datetime,
    kickoff_at: datetime,
) -> PredictionRow:
    """Create a prediction once; caller owns transaction commit/rollback."""
    required = (owner_id, prediction_key, league_id, subject_type, subject_id, position,
                prediction_type, scoring_format, model_version)
    if any(not isinstance(value, str) or not value.strip() for value in required):
        raise ValueError("prediction identity fields must be non-empty strings")
    if not isinstance(evidence_snapshot, dict) or not evidence_snapshot:
        raise ValueError("a non-empty evidence snapshot is required")
    if not all(isinstance(value, datetime) and value.tzinfo is not None
               for value in (issued_at, lock_at, kickoff_at)):
        raise ValueError("prediction timestamps must be timezone-aware")
    if issued_at >= lock_at or lock_at > kickoff_at:
        raise ValueError("prediction must be issued before its lock and kickoff")
    if not isinstance(predicted_value, (int, float)):
        raise ValueError("predicted value must be numeric")
    if confidence is not None and not 0 <= confidence <= 1:
        raise ValueError("confidence must be between zero and one")
    if season < 2000 or week < 1 or week > 22 or season_type not in {"REG", "PRE", "POST"}:
        raise ValueError("invalid season or week identity")
    payload = {
        "owner_id": owner_id, "prediction_key": prediction_key, "league_id": league_id,
        "season": season, "week": week, "season_type": season_type,
        "subject_type": subject_type, "subject_id": subject_id, "position": position,
        "prediction_type": prediction_type, "scoring_format": scoring_format,
        "predicted_value": float(predicted_value), "confidence": confidence,
        "model_version": model_version, "evidence_snapshot": evidence_snapshot,
        "issued_at": issued_at.isoformat(), "lock_at": lock_at.isoformat(),
        "kickoff_at": kickoff_at.isoformat(),
    }
    row = PredictionRow(**{key: value for key, value in payload.items()
                           if key not in {"owner_id", "prediction_key", "evidence_snapshot",
                                          "issued_at", "lock_at", "kickoff_at"}},
                        owner_id=owner_id, prediction_key=prediction_key,
                        evidence_snapshot=evidence_snapshot, issued_at=issued_at,
                        lock_at=lock_at, kickoff_at=kickoff_at,
                        prediction_digest=_canonical_digest(payload))
    session.add(row)
    session.flush()
    return row


@event.listens_for(PredictionRow, "before_update")
@event.listens_for(PredictionRow, "before_delete")
def _prevent_prediction_mutation(mapper, connection, target):
    raise ValueError("prediction ledger entries are append-only")


@event.listens_for(PredictionOutcomeRow, "before_update")
@event.listens_for(PredictionOutcomeRow, "before_delete")
def _prevent_outcome_mutation(mapper, connection, target):
    raise ValueError("prediction outcomes are append-only")
