"""Explicitly confirmed weekly NFL result scoring orchestration."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.integrations.nflverse_results import (
    HttpGetter,
    fetch_weekly_player_results,
)
from app.services.result_reconciliation import preview_weekly_result_reconciliation
from app.services.results_scoring import score_finalized_player_week


def score_weekly_results_refresh(
    session: Session,
    *,
    owner_id: str,
    season: int,
    week: int,
    confirmed_final: bool,
    season_type: str = "REG",
    retrieved_at: datetime | None = None,
    scored_at: datetime | None = None,
    client: HttpGetter | None = None,
) -> dict:
    """Fetch, preflight, and score one owner's week after explicit final confirmation.

    This function never commits the caller's transaction. The caller must commit
    after reviewing the returned report or roll back if the surrounding operation
    should not be persisted. Any known correction conflict blocks the whole batch
    before the scoring service is invoked.
    """
    if not owner_id:
        raise ValueError("owner_id is required")
    if confirmed_final is not True:
        raise ValueError("explicit final confirmation is required before scoring")

    retrieval_timestamp = retrieved_at or datetime.now(UTC)
    results = fetch_weekly_player_results(
        season,
        week,
        season_type=season_type,
        retrieved_at=retrieval_timestamp,
        client=client,
    )
    if not results:
        raise ValueError("weekly scoring blocked: finalized results feed returned no rows")

    preview = preview_weekly_result_reconciliation(
        session,
        results,
        owner_id=owner_id,
        season=season,
        week=week,
        season_type=season_type,
    )
    correction_count = preview["counts"].get("correction_review", 0)
    if correction_count:
        raise ValueError(
            "weekly scoring blocked: reconciliation contains "
            f"{correction_count} correction(s) requiring review"
        )

    scored_count = score_finalized_player_week(
        session,
        results,
        owner_id=owner_id,
        confirmed_final=True,
        scored_at=scored_at,
    )
    return {
        "status": "scored_pending_caller_commit",
        "owner_id": owner_id,
        "season": season,
        "week": week,
        "season_type": season_type.upper(),
        "source": "nflverse:stats_player_week",
        "retrieved_at": retrieval_timestamp.isoformat(),
        "feed_row_count": len(results),
        "reconciliation": preview,
        "outcomes_created": scored_count,
        "scoring_performed": True,
        "final_confirmation": True,
        "caller_commit_required": True,
    }
