"""Walk-forward meta-ensemble that learns model reliability separately by position.

Only forecasts and results finalized before the target week's cutoff can affect
weights. The ensemble remains a challenger until it beats frozen baselines on
chronological holdout weeks.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import datetime
from statistics import mean

from dna.blind_backtest import ActualResult, score_locked_recommendations

BASE_MODELS = (
    "preseason_only",
    "rolling_mean",
    "dna_adaptive",
    "dna_calibrated",
    "dna_position_specialist",
)
POSITIONS = ("QB", "RB", "WR", "TE", "K", "DEF")


def _timestamp(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("timestamps must be timezone-aware")
    return parsed


def walk_forward_model_weights(
    ledgers: Mapping[str, Sequence[Mapping]],
    actual_results: Sequence[ActualResult],
    *,
    position: str,
    target_week: int,
    as_of: str,
    min_samples: int = 20,
    skill_share: float = 0.5,
) -> dict[str, float]:
    """Blend equal weights with inverse-MAE skill weights from prior finalized games."""
    if position not in POSITIONS:
        raise ValueError(f"unsupported position: {position}")
    if min_samples < 1 or not 0 <= skill_share <= 1:
        raise ValueError("invalid sample gate or skill share")
    cutoff = _timestamp(as_of)
    actuals = {
        (row.player_id, row.week): row
        for row in actual_results
        if row.final and row.week < target_week and _timestamp(row.finalized_at) <= cutoff
    }
    errors: dict[str, list[float]] = {name: [] for name in BASE_MODELS}
    for model in BASE_MODELS:
        for forecast in ledgers.get(model, ()):
            if forecast["position"] != position or int(forecast["week"]) >= target_week:
                continue
            actual = actuals.get((str(forecast["player_id"]), int(forecast["week"])))
            if actual is not None and actual.position == position:
                errors[model].append(abs(float(forecast["projected_points"]) - actual.actual_points))

    equal = 1.0 / len(BASE_MODELS)
    if min((len(values) for values in errors.values()), default=0) < min_samples:
        return {name: equal for name in BASE_MODELS}
    pooled = [value for values in errors.values() for value in values]
    anchor = sorted(pooled)[len(pooled) // 2] if pooled else 1.0
    skill: dict[str, float] = {}
    for name, values in errors.items():
        smoothed_mae = 0.75 * mean(values) + 0.25 * anchor
        skill[name] = 1.0 / max(smoothed_mae, 0.25)
    total = sum(skill.values())
    skill_weights = {name: value / total for name, value in skill.items()}
    return {
        name: (1.0 - skill_share) * equal + skill_share * skill_weights[name]
        for name in BASE_MODELS
    }


def build_meta_ensemble_ledger(
    model_ledgers: Mapping[str, Sequence[Mapping]],
    actual_results: Sequence[ActualResult],
    week_entries: Sequence[Mapping],
    *,
    min_samples: int = 20,
    skill_share: float = 0.5,
) -> tuple[list[dict], dict[str, dict[str, float]]]:
    """Create point forecasts and independently blended rank order, week by week."""
    by_model_week: dict[str, dict[tuple[int, str], Mapping]] = {}
    for model in BASE_MODELS:
        by_model_week[model] = {
            (int(row["week"]), str(row["player_id"])): row
            for row in model_ledgers.get(model, ())
        }
    ensemble: list[dict] = []
    weight_history: dict[str, dict[str, float]] = {}
    for entry in sorted(week_entries, key=lambda row: int(row["week"])):
        week = int(entry["week"])
        issued_at = str(entry["issued_at"])
        # Weights and rank lookups are calculated once per position/week, not once
        # per player. This keeps the full-season replay linear in the player pool.
        weights_by_position = {
            position: walk_forward_model_weights(
                model_ledgers, actual_results, position=position,
                target_week=week, as_of=issued_at,
                min_samples=min_samples, skill_share=skill_share,
            )
            for position in POSITIONS
        }
        specialist_rows = [
            row for (row_week, _), row in by_model_week["dna_position_specialist"].items()
            if row_week == week
        ]
        specialist_rows.sort(
            key=lambda row: (-float(row["projected_points"]), str(row["player_id"]))
        )
        specialist_rank = {
            str(row["player_id"]): index + 1
            for index, row in enumerate(specialist_rows)
        }
        for position, weights in weights_by_position.items():
            weight_history[f"{week}:{position}"] = weights

        players = sorted({
            player_id
            for model in BASE_MODELS
            for forecast_week, player_id in by_model_week[model]
            if forecast_week == week
        })
        raw_rows = []
        for player_id in players:
            rows = {
                model: by_model_week[model].get((week, player_id))
                for model in BASE_MODELS
            }
            available = {name: row for name, row in rows.items() if row is not None}
            if len(available) != len(BASE_MODELS):
                continue
            position = str(next(iter(available.values()))["position"])
            weights = weights_by_position[position]
            prediction = sum(
                weights[name] * float(available[name]["projected_points"])
                for name in BASE_MODELS
            )
            lower = sum(
                weights[name] * float(available[name]["lower_points"])
                for name in BASE_MODELS
            )
            upper = sum(
                weights[name] * float(available[name]["upper_points"])
                for name in BASE_MODELS
            )
            raw_rows.append({
                "player_id": player_id,
                "position": position,
                "name": str(available["dna_adaptive"]["name"]),
                "week": week,
                "projected_points": prediction,
                "lower_points": min(lower, prediction),
                "upper_points": max(upper, prediction),
                "issued_at": issued_at,
                "model_version": "dna-position-meta-ensemble-v1",
                "scoring_format": str(available["dna_adaptive"]["scoring_format"]),
                "source_snapshot": str(available["dna_adaptive"]["source_snapshot"]),
                "_adaptive_rank": int(available["dna_adaptive"]["rank"]),
                "_specialist_rank": specialist_rank.get(player_id, int(available["dna_adaptive"]["rank"])),
                "_weights": weights,
            })
        for position in POSITIONS:
            cohort = [row for row in raw_rows if row["position"] == position]
            cohort.sort(key=lambda row: (
                0.65 * row["_adaptive_rank"] + 0.35 * row["_specialist_rank"],
                row["player_id"],
            ))
            for rank, row in enumerate(cohort, start=1):
                row["rank"] = rank
                row["prediction_key"] = f"{week}:{position}:{row['player_id']}:dna-position-meta-ensemble-v1"
                row["locked"] = True
                row["ranking_signal"] = "65% adaptive rank + 35% position-specialist rank"
                row["model_weights"] = dict(row.pop("_weights"))
                row.pop("_adaptive_rank")
                row.pop("_specialist_rank")
                ensemble.append(row)
    return ensemble, weight_history


def score_meta_ensemble(
    ledger: Sequence[Mapping], actual_results: Sequence[ActualResult]
) -> dict[str, dict]:
    return score_locked_recommendations(ledger, actual_results)
