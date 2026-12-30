"""Explicitly finalize source-verified weekly player results against forecasts."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.models import PlayerCrosswalkRow
from app.db.predictions import PredictionOutcomeRow, PredictionRow
from app.integrations.nflverse_results import WeeklyPlayerResult
from app.services.prediction_ledger import record_outcome
from app.services.start_sit_accuracy import score_finalized_start_sit_decisions


def _matches_existing_outcome(outcome: PredictionOutcomeRow, result: WeeklyPlayerResult) -> bool:
    """Only treat a retry as idempotent when its source identity and value are unchanged."""
    return (
        outcome.actual_value == result.fantasy_points_ppr
        and outcome.actual_source == result.source
        and outcome.source_record_id == result.source_record_id
    )


def score_finalized_player_week(
    session: Session,
    results: Iterable[WeeklyPlayerResult],
    *,
    owner_id: str,
    confirmed_final: bool,
    scored_at: datetime | None = None,
) -> int:
    """Score one tenant's explicitly final PPR projections and rankings.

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
    result_rows = list(results)
    count = 0
    for result in result_rows:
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
                PredictionRow.prediction_type.in_(("projection", "ranking")),
                PredictionRow.scoring_format == "ppr",
            )
        ).all()
        for prediction in predictions:
            existing_outcome = session.scalar(
                select(PredictionOutcomeRow).where(
                    PredictionOutcomeRow.prediction_id == prediction.id
                )
            )
            if existing_outcome is not None:
                if not _matches_existing_outcome(existing_outcome, result):
                    raise ValueError(
                        "conflicting finalized result for an immutable prediction outcome"
                    )
                continue

            try:
                # A savepoint lets a concurrent scorer lose the unique-constraint race
                # without poisoning the caller's outer transaction.
                with session.begin_nested():
                    record_outcome(
                        session,
                        owner_id=owner_id,
                        prediction_id=prediction.id,
                        actual_value=result.fantasy_points_ppr,
                        actual_source=result.source,
                        source_record_id=result.source_record_id,
                        retrieved_at=result.retrieved_at,
                        scored_at=scoring_time,
                    )
            except IntegrityError:
                # Another worker may have committed the same outcome after our read.
                # Accept only an exact logical replay; never hide a conflicting result.
                concurrent_outcome = session.scalar(
                    select(PredictionOutcomeRow).where(
                        PredictionOutcomeRow.prediction_id == prediction.id
                    )
                )
                if concurrent_outcome is None or not _matches_existing_outcome(
                    concurrent_outcome, result
                ):
                    raise
                continue
            count += 1

    # Score paired start/sit counterfactuals only after both players have verified
    # final PPR results. This is a separate metric from projection accuracy.
    score_finalized_start_sit_decisions(
        session,
        result_rows,
        owner_id=owner_id,
        confirmed_final=confirmed_final,
        scored_at=scoring_time,
    )
    return count
