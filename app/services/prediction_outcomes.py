"""Tenant-safe, append-only capture of verified prediction outcomes."""
from __future__ import annotations

import math
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.predictions import PredictionOutcomeRow, PredictionRow


def record_prediction_outcome(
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
    """Append an outcome only when its prediction belongs to the authenticated tenant.

    The caller supplies owner_id from verified authentication, never request data.
    This function flushes but does not commit; the request/service boundary owns the
    transaction. Database uniqueness plus mapper guards prevent duplicate/ORM edits.
    """
    if not isinstance(owner_id, str) or not owner_id.strip():
        raise ValueError("authenticated owner identity is required")
    if not isinstance(prediction_id, str) or not prediction_id.strip():
        raise ValueError("prediction identity is required")
    if not isinstance(actual_value, (int, float)) or not math.isfinite(float(actual_value)):
        raise ValueError("actual value must be a finite number")
    if not isinstance(actual_source, str) or not actual_source.strip():
        raise ValueError("actual source is required")
    if not isinstance(source_record_id, str) or not source_record_id.strip():
        raise ValueError("source record identity is required")
    timestamps = (retrieved_at, scored_at)
    if any(not isinstance(value, datetime) or value.tzinfo is None
           or value.utcoffset() is None for value in timestamps):
        raise ValueError("outcome timestamps must be timezone-aware")
    if scored_at < retrieved_at:
        raise ValueError("scored_at cannot precede retrieved_at")

    prediction = session.scalar(
        select(PredictionRow).where(
            PredictionRow.id == prediction_id,
            PredictionRow.owner_id == owner_id,
        )
    )
    if prediction is None:
        # Same response for missing and foreign-tenant IDs avoids an existence oracle.
        raise LookupError("prediction not found for authenticated tenant")
    if retrieved_at < prediction.kickoff_at:
        raise ValueError("outcomes cannot be captured before the event kickoff")

    outcome = PredictionOutcomeRow(
        prediction_id=prediction.id,
        actual_value=float(actual_value),
        actual_source=actual_source.strip(),
        source_record_id=source_record_id.strip(),
        retrieved_at=retrieved_at,
        scored_at=scored_at,
    )
    session.add(outcome)
    session.flush()
    return outcome
