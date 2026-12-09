"""Controlled, read-only orchestration for weekly NFL result refresh previews."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy.orm import Session

from app.integrations.nflverse_results import (
    HttpGetter,
    fetch_weekly_player_results,
)
from app.services.result_reconciliation import preview_weekly_result_reconciliation


def preview_weekly_results_refresh(
    session: Session,
    *,
    owner_id: str,
    season: int,
    week: int,
    season_type: str = "REG",
    retrieved_at: datetime | None = None,
    client: HttpGetter | None = None,
) -> dict:
    """Fetch and reconcile one owner's weekly results without scoring or writing.

    Scoring is intentionally a separate, explicitly confirmed operation. This
    preview is safe to run repeatedly and never changes prediction/outcome rows.
    """
    if not owner_id:
        raise ValueError("owner_id is required")

    results = fetch_weekly_player_results(
        season,
        week,
        season_type=season_type,
        retrieved_at=retrieved_at,
        client=client,
    )
    reconciliation = preview_weekly_result_reconciliation(
        session,
        results,
        owner_id=owner_id,
        season=season,
        week=week,
        season_type=season_type,
    )
    retrieval_time = (
        results[0].retrieved_at.isoformat()
        if results
        else (retrieved_at.isoformat() if retrieved_at else None)
    )

    return {
        "status": "preview_only",
        "owner_id": owner_id,
        "season": season,
        "week": week,
        "season_type": season_type.upper(),
        "source": "nflverse:stats_player_week",
        "retrieved_at": retrieval_time,
        "feed_row_count": len(results),
        "reconciliation": reconciliation,
        "scoring_performed": False,
        "final_confirmation_required_to_score": True,
        "writes_performed": 0,
    }
