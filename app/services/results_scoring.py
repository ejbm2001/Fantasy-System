"""Explicitly finalize source-verified weekly player results against forecasts."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Iterable

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.predictions import PredictionRow
from app.integrations.nflverse_results import WeeklyPlayerResult
from app.services.prediction_ledger import record_outcome


def score_finalized_player_week(
    session: Session,
    results: Iterable[WeeklyPlayerResult],
    *,
    confirmed_final: bool,
    scored_at: datetime | None = None,
) -> int:
    """Score matching player projection rows only after an operator confirms final stats.

    nflverse recommends a later-week refresh to include official stat corrections.
    This explicit gate prevents a nightly preliminary feed from irreversibly scoring
    the one-time immutable outcome row.
    """
    if not confirmed_final:
        raise ValueError("weekly results must be explicitly confirmed final before scoring")
    scoring_time = scored_at or datetime.now(UTC)
    if scoring_time.tzinfo is None or scoring_time.utcoffset() is None:
        raise ValueError("scored_at must include a timezone")
    count = 0
    for result in results:
        predictions = session.scalars(
            select(PredictionRow).where(
                PredictionRow.subject_type == "player",
                PredictionRow.subject_id == result.player_id,
                PredictionRow.season == result.season,
                PredictionRow.week == result.week,
                PredictionRow.prediction_type == "projection",
            )
        ).all()
        for prediction in predictions:
            record_outcome(
                session,
                prediction_id=prediction.id,
                actual_value=result.fantasy_points_ppr,
                actual_source=result.source,
                source_record_id=result.source_record_id,
                retrieved_at=result.retrieved_at,
                scored_at=scoring_time,
            )
            count += 1
    return count
