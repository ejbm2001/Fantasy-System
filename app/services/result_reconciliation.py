"""Read-only reconciliation preview for weekly nflverse result refreshes.

The preview separates first-time scoring from immutable-outcome corrections. It
never writes outcomes or silently overwrites an already-scored forecast.
"""
from __future__ import annotations

from collections import Counter
from collections.abc import Iterable

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import PlayerCrosswalkRow
from app.db.predictions import PredictionOutcomeRow, PredictionRow
from app.integrations.nflverse_results import WeeklyPlayerResult


def preview_weekly_result_reconciliation(
    session: Session,
    results: Iterable[WeeklyPlayerResult],
    *,
    owner_id: str,
    season: int,
    week: int,
    season_type: str = "REG",
) -> dict:
    """Classify feed rows for one owner without changing prediction or outcome data.

    Statuses: ready_to_score, already_scored, correction_review,
    unmapped_player, and no_matching_prediction.
    """
    if not owner_id:
        raise ValueError("owner_id is required")
    season_type = season_type.upper()
    if season_type not in {"REG", "POST"}:
        raise ValueError("season_type must be REG or POST")
    if season < 1999 or not 1 <= week <= 22:
        raise ValueError("season or week is outside supported NFL bounds")

    items = []
    counts: Counter[str] = Counter()
    for result in results:
        if (result.season, result.week, result.season_type.upper()) != (
            season,
            week,
            season_type,
        ):
            raise ValueError("result row does not match requested season/week scope")

        canonical_id = session.scalar(
            select(PlayerCrosswalkRow.canonical_player_id).where(
                PlayerCrosswalkRow.provider == "nflverse",
                PlayerCrosswalkRow.provider_player_id == result.player_id,
            )
        )
        prediction_ids: list[str] = []
        if canonical_id is None:
            status = "unmapped_player"
        else:
            predictions = session.scalars(
                select(PredictionRow).where(
                    PredictionRow.owner_id == owner_id,
                    PredictionRow.subject_type == "player",
                    PredictionRow.subject_id == canonical_id,
                    PredictionRow.season == season,
                    PredictionRow.week == week,
                    PredictionRow.season_type == season_type,
                    PredictionRow.prediction_type.in_(("projection", "ranking")),
                    PredictionRow.scoring_format == "ppr",
                )
            ).all()
            prediction_ids = [prediction.id for prediction in predictions]
            if not predictions:
                status = "no_matching_prediction"
            else:
                outcomes = session.scalars(
                    select(PredictionOutcomeRow).where(
                        PredictionOutcomeRow.prediction_id.in_(prediction_ids)
                    )
                ).all()
                outcome_by_prediction = {row.prediction_id: row for row in outcomes}
                if not outcomes:
                    status = "ready_to_score"
                elif any(
                    row.actual_value != result.fantasy_points_ppr
                    or row.actual_source != result.source
                    or row.source_record_id != result.source_record_id
                    for row in outcomes
                ):
                    status = "correction_review"
                else:
                    status = "already_scored"

        counts[status] += 1
        items.append(
            {
                "player_id": result.player_id,
                "canonical_player_id": canonical_id,
                "source_record_id": result.source_record_id,
                "actual_points": result.fantasy_points_ppr,
                "status": status,
                "prediction_ids": prediction_ids,
            }
        )

    return {
        "owner_id": owner_id,
        "season": season,
        "week": week,
        "season_type": season_type,
        "feed_row_count": len(items),
        "counts": dict(counts),
        "items": items,
        "writes_performed": 0,
    }
