"""Tenant-scoped accuracy reports derived only from persisted prediction outcomes."""

from __future__ import annotations

from collections import defaultdict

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


def _average_ranks(values: list[float], *, descending: bool) -> list[float]:
    """Return one-based average ranks, assigning equal values the same midrank."""
    ordered = sorted(enumerate(values), key=lambda item: item[1], reverse=descending)
    ranks = [0.0] * len(values)
    start = 0
    while start < len(ordered):
        end = start + 1
        while end < len(ordered) and ordered[end][1] == ordered[start][1]:
            end += 1
        average_rank = ((start + 1) + end) / 2
        for index, _ in ordered[start:end]:
            ranks[index] = average_rank
        start = end
    return ranks


def _spearman(predicted_ranks: list[float], actual_values: list[float]) -> float | None:
    """Spearman rank correlation with average ranks for ties."""
    if len(predicted_ranks) < 2:
        return None
    predicted_order = _average_ranks(predicted_ranks, descending=False)
    actual_order = _average_ranks(actual_values, descending=True)
    predicted_mean = sum(predicted_order) / len(predicted_order)
    actual_mean = sum(actual_order) / len(actual_order)
    covariance = sum(
        (predicted - predicted_mean) * (actual - actual_mean)
        for predicted, actual in zip(predicted_order, actual_order, strict=True)
    )
    predicted_ss = sum((rank - predicted_mean) ** 2 for rank in predicted_order)
    actual_ss = sum((rank - actual_mean) ** 2 for rank in actual_order)
    denominator = (predicted_ss * actual_ss) ** 0.5
    if denominator == 0:
        return None
    return covariance / denominator


def ranking_accuracy_report(
    session: Session,
    *,
    owner_id: str,
    season: int,
    week: int | None = None,
    season_type: str = "REG",
    league_id: str | None = None,
    position: str | None = None,
    top_k: int = 5,
) -> dict:
    """Measure rank ordering against final fantasy points within comparable cohorts.

    prediction.predicted_value stores the published rank (1 is best); the linked
    immutable outcome stores actual fantasy points. Cohorts are kept separate by
    week, position, scoring format and league to avoid comparing unlike rankings.
    """
    season_type = season_type.upper()
    if season_type not in {"REG", "POST"}:
        raise ValueError("season_type must be REG or POST")
    if not owner_id:
        raise ValueError("owner_id is required")
    if top_k < 1 or top_k > 25:
        raise ValueError("top_k must be between 1 and 25")
    statement = (
        select(PredictionRow, PredictionOutcomeRow)
        .join(PredictionOutcomeRow, PredictionOutcomeRow.prediction_id == PredictionRow.id)
        .where(
            PredictionRow.owner_id == owner_id,
            PredictionRow.season == season,
            PredictionRow.season_type == season_type,
            PredictionRow.prediction_type == "ranking",
            PredictionRow.subject_type == "player",
        )
    )
    if week is not None:
        statement = statement.where(PredictionRow.week == week)
    if league_id is not None:
        statement = statement.where(PredictionRow.league_id == league_id)
    if position is not None:
        statement = statement.where(PredictionRow.position == position.upper())

    cohorts: dict[tuple, list] = defaultdict(list)
    for prediction, outcome in session.execute(statement).all():
        cohort_key = (
            prediction.week,
            prediction.position,
            prediction.scoring_format,
            prediction.league_id,
        )
        cohorts[cohort_key].append((prediction, outcome))

    correlations: list[float] = []
    top_k_hits = 0
    top_k_total = 0
    player_count = 0
    cohort_count = 0
    for rows in cohorts.values():
        if len(rows) < 2:
            continue
        predictions = [row[0] for row in rows]
        outcomes = [row[1] for row in rows]
        predicted = [float(row.predicted_value) for row in predictions]
        actual = [float(row.actual_value) for row in outcomes]
        correlation = _spearman(predicted, actual)
        if correlation is not None:
            correlations.append(correlation)

        limit = min(top_k, len(rows))
        predicted_top = {
            index
            for index, _ in sorted(
                enumerate(predicted), key=lambda item: (item[1], item[0])
            )[:limit]
        }
        actual_top = {
            index
            for index, _ in sorted(
                enumerate(actual), key=lambda item: (-item[1], item[0])
            )[:limit]
        }
        top_k_hits += len(predicted_top & actual_top)
        top_k_total += limit
        player_count += len(rows)
        cohort_count += 1

    return {
        "owner_id": owner_id,
        "season": season,
        "week": week,
        "season_type": season_type,
        "league_id": league_id,
        "position": position.upper() if position else None,
        "top_k": top_k,
        "cohort_count": cohort_count,
        "player_count": player_count,
        "spearman_rank_correlation": (
            sum(correlations) / len(correlations) if correlations else None
        ),
        "top_k_hit_rate": top_k_hits / top_k_total if top_k_total else None,
        "top_k_hits": top_k_hits,
        "top_k_total": top_k_total,
    }
