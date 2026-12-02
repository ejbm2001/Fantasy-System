"""Explicitly finalize source-verified weekly player results against forecasts."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Iterable

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import PlayerCrosswalkRow
from app.db.predictions import PredictionOutcomeRow, PredictionRow
from app.integrations.nflverse_results import WeeklyPlayerResult
from app.services.prediction_ledger import record_outcome


def score_finalized_player_week(
    session: Session,
    results: Iterable[WeeklyPlayerResult],
    *,
    owner_id: str,
    confirmed_final: bool,
    scored_at: datetime | None = None,
) -> int:
    """Score one tenant's explicitly final PPR forecasts, safely and idempotently.

    nflverse recommends a later-week refresh to include official stat corrections.
    This gate prevents preliminary data from irreversibly scoring immutable outcomes.
    Custom and non-PPR league formats are deliberately excluded: nflverse's PPR field
    cannot be substituted for a user's league-specific scoring rules.
    """
    if not owner_id:
        raise ValueError("owner_id is required")
    if not confirmed_final:
        raise ValueError("weekly results must be explicitly confirmed final before scoring")
    scoring_time = scored_at or datetime.now(UTC)
    if scoring_time.tzinfo is None or scoring_time.utcoffset() is None:
        raise ValueError("scored_at must include a timezone")
    count = 0
    for result in results:
        canonical_id = session.scalar(
            select(PlayerCrosswalkRow.canonical_player_id).where(
                PlayerCrosswalkRow.provider == "nflverse",
                PlayerCrosswalkRow.provider_player_id == result.player_id,
            )
        )
        if canonical_id is None:
            continue
        predictions = session.scalars(
            select(PredictionRow).where(
                PredictionRow.owner_id == owner_id,
                PredictionRow.subject_type == "player",
                PredictionRow.subject_id == canonical_id,
                PredictionRow.season == result.season,
                PredictionRow.week == result.week,
                PredictionRow.season_type == result.season_type,
                PredictionRow.prediction_type == "projection",
                PredictionRow.scoring_format == "ppr",
            )
        ).all()
        for prediction in predictions:
            existing_outcome = session.scalar(
                select(PredictionOutcomeRow.id).where(
                    PredictionOutcomeRow.prediction_id == prediction.id
                )
            )
            if existing_outcome is not None:
                continue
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
