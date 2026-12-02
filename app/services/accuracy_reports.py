"""Tenant-scoped accuracy reports derived only from persisted prediction outcomes."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.predictions import PredictionOutcomeRow, PredictionRow
from app.services.prediction_ledger import projection_accuracy


def projection_accuracy_report(
    session: Session,
    *,
    owner_id: str,
    season: int,
    week: int | None = None,
    season_type: str = "REG",
    league_id: str | None = None,
    position: str | None = None,
) -> dict:
    """Calculate projection error for one owner's scored forecasts only."""
    season_type = season_type.upper()
    if season_type not in {"REG", "POST"}:
        raise ValueError("season_type must be REG or POST")
    if not owner_id:
        raise ValueError("owner_id is required")
    statement = (
        select(PredictionRow, PredictionOutcomeRow)
        .join(PredictionOutcomeRow, PredictionOutcomeRow.prediction_id == PredictionRow.id)
        .where(
            PredictionRow.owner_id == owner_id,
            PredictionRow.season == season,
            PredictionRow.season_type == season_type,
            PredictionRow.prediction_type == "projection",
        )
    )
    if week is not None:
        statement = statement.where(PredictionRow.week == week)
    if league_id is not None:
        statement = statement.where(PredictionRow.league_id == league_id)
    if position is not None:
        statement = statement.where(PredictionRow.position == position.upper())
    rows = session.execute(statement).all()
    metrics = projection_accuracy(
        (prediction.predicted_value, outcome.actual_value)
        for prediction, outcome in rows
    )
    return {
        "owner_id": owner_id,
        "season": season,
        "week": week,
        "season_type": season_type,
        "league_id": league_id,
        "position": position.upper() if position else None,
        **metrics,
    }
