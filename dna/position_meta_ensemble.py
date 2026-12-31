"""Leakage-safe position-specific ensemble and champion selection."""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import datetime
from math import ceil
from statistics import mean

from dna.blind_backtest import ActualResult, score_locked_recommendations

BASE_MODELS = (
    "preseason_only", "rolling_mean", "dna_adaptive",
    "dna_calibrated", "dna_position_specialist",
)
POSITIONS = ("QB", "RB", "WR", "TE", "K", "DEF")


def _timestamp(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("timestamps must be timezone-aware")
    return parsed


def _nearest_rank(values: Sequence[float], probability: float) -> float:
    if not values or not 0 < probability <= 1:
        raise ValueError("nearest-rank quantile requires values and probability in (0, 1]")
    ordered = sorted(float(value) for value in values)
    index = max(0, min(len(ordered) - 1, ceil(probability * len(ordered)) - 1))
    return ordered[index]

def _conformal_radius(values: Sequence[float], coverage: float) -> float:
    """Finite-sample split-conformal absolute-error radius."""
    if not values or not 0 < coverage < 1:
        raise ValueError("conformal radius requires values and coverage in (0, 1)")
    ordered = sorted(float(value) for value in values)
    rank = min(len(ordered), ceil((len(ordered) + 1) * coverage))
    return ordered[max(0, rank - 1)]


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
    skill = {
        name: 1.0 / max(0.75 * mean(values) + 0.25 * anchor, 0.25)
        for name, values in errors.items()
    }
    total = sum(skill.values())
    return {
        name: (1.0 - skill_share) * equal + skill_share * skill[name] / total
        for name in BASE_MODELS
    }


def build_meta_ensemble_ledger(
    model_ledgers: Mapping[str, Sequence[Mapping]],
    actual_results: Sequence[ActualResult],
    week_entries: Sequence[Mapping],
    *,
    min_samples: int = 20,
    skill_share: float = 0.5,
    min_interval_samples: int = 30,
    interval_coverage: float = 0.80,
) -> tuple[list[dict], dict[str, dict[str, float]]]:
    """Create point forecasts, rankings and leakage-safe calibrated intervals."""
    if min_interval_samples < 1 or not 0 < interval_coverage < 1:
        raise ValueError("invalid interval sample gate or coverage")
    indexed = {
        model: {
            (int(row["week"]), str(row["player_id"])): row
            for row in model_ledgers.get(model, ())
        }
        for model in BASE_MODELS
    }
    actual_by_key = {
        (row.player_id, row.week): row for row in actual_results if row.final
    }
    ensemble: list[dict] = []
    weight_history: dict[str, dict[str, float]] = {}
    for entry in sorted(week_entries, key=lambda row: int(row["week"])):
        week, issued_at = int(entry["week"]), str(entry["issued_at"])
        cutoff = _timestamp(issued_at)
        interval_radii: dict[str, float | None] = {}
        interval_counts: dict[str, int] = {}
        for pos in POSITIONS:
            prior_errors = []
            for forecast in ensemble:
                if forecast["position"] != pos or int(forecast["week"]) >= week:
                    continue
                actual = actual_by_key.get((str(forecast["player_id"]), int(forecast["week"])))
                if (
                    actual is not None and actual.position == pos
                    and _timestamp(actual.finalized_at) <= cutoff
                ):
                    prior_errors.append(
                        abs(float(forecast["projected_points"]) - actual.actual_points)
                    )
            interval_counts[pos] = len(prior_errors)
            interval_radii[pos] = (
                _conformal_radius(prior_errors, interval_coverage)
                if len(prior_errors) >= min_interval_samples else None
            )
        weights_by_position = {
            pos: walk_forward_model_weights(
                model_ledgers, actual_results, position=pos, target_week=week,
                as_of=issued_at, min_samples=min_samples, skill_share=skill_share,
            )
            for pos in POSITIONS
        }
        # Rank specialist candidates within their own position. A global rank
        # would make position ranks incomparable and distort cross-position blends.
        specialist_rank: dict[str, int] = {}
        for pos in POSITIONS:
            specialist_rows = [
                row for (row_week, _), row in indexed["dna_position_specialist"].items()
                if row_week == week and row["position"] == pos
            ]
            specialist_rows.sort(
                key=lambda row: (-float(row["projected_points"]), str(row["player_id"]))
            )
            specialist_rank.update({
                str(row["player_id"]): rank
                for rank, row in enumerate(specialist_rows, start=1)
            })
        for pos, weights in weights_by_position.items():
            weight_history[f"{week}:{pos}"] = weights

        players = sorted({
            player_id for model in BASE_MODELS
            for forecast_week, player_id in indexed[model] if forecast_week == week
        })
        raw_rows = []
        for player_id in players:
            rows = {model: indexed[model].get((week, player_id)) for model in BASE_MODELS}
            available = {name: row for name, row in rows.items() if row is not None}
            if len(available) != len(BASE_MODELS):
                continue
            pos = str(available["dna_adaptive"]["position"])
            weights = weights_by_position[pos]
            prediction = sum(weights[m] * float(available[m]["projected_points"]) for m in BASE_MODELS)
            lower = sum(weights[m] * float(available[m]["lower_points"]) for m in BASE_MODELS)
            upper = sum(weights[m] * float(available[m]["upper_points"]) for m in BASE_MODELS)
            calibrated_radius = interval_radii[pos]
            if calibrated_radius is not None:
                lower = prediction - calibrated_radius
                upper = prediction + calibrated_radius
            raw_rows.append({
                "player_id": player_id,
                "position": pos,
                "name": str(available["dna_adaptive"]["name"]),
                "week": week,
                "projected_points": prediction,
                "lower_points": min(lower, prediction),
                "upper_points": max(upper, prediction),
                "issued_at": issued_at,
                "model_version": "dna-position-meta-ensemble-v1",
                "scoring_format": str(available["dna_adaptive"]["scoring_format"]),
                "source_snapshot": str(available["dna_adaptive"]["source_snapshot"]),
                "interval_calibration": (
                    f"walk_forward_split_conformal_{interval_coverage:.0%}"
                    if calibrated_radius is not None else "uncalibrated_model_interval_fallback"
                ),
                "interval_sample_count": interval_counts[pos],
                "_adaptive_rank": int(available["dna_adaptive"]["rank"]),
                "_specialist_rank": specialist_rank.get(player_id, int(available["dna_adaptive"]["rank"])),
                "_weights": weights,
            })
        for pos in POSITIONS:
            cohort = [row for row in raw_rows if row["position"] == pos]
            cohort.sort(key=lambda row: (
                0.65 * row["_adaptive_rank"] + 0.35 * row["_specialist_rank"],
                row["player_id"],
            ))
            for rank, row in enumerate(cohort, start=1):
                row["rank"] = rank
                row["prediction_key"] = f"{week}:{pos}:{row['player_id']}:dna-position-meta-ensemble-v1"
                row["locked"] = True
                row["ranking_signal"] = "65% adaptive rank + 35% position-specialist rank"
                row["model_weights"] = dict(row.pop("_weights"))
                row.pop("_adaptive_rank")
                row.pop("_specialist_rank")
                ensemble.append(row)
    return ensemble, weight_history


def build_position_champion_ledger(
    model_ledgers: Mapping[str, Sequence[Mapping]],
    actual_results: Sequence[ActualResult],
    week_entries: Sequence[Mapping],
    *,
    min_point_samples: int = 20,
    min_rank_weeks: int = 4,
    top_k: int = 12,
    min_interval_samples: int = 30,
    interval_coverage: float = 0.80,
) -> tuple[list[dict], dict[str, dict[str, object]]]:
    """Select point/ranking champions and calibrate uncertainty from prior errors only."""
    if min_point_samples < 1 or min_rank_weeks < 1 or top_k < 1 or min_interval_samples < 1:
        raise ValueError("sample gates and top_k must be positive")
    if not 0 < interval_coverage < 1:
        raise ValueError("interval_coverage must be between zero and one")
    actuals = {(row.player_id, row.week): row for row in actual_results if row.final}
    indexed = {
        model: {
            (int(row["week"]), str(row["player_id"])): row
            for row in model_ledgers.get(model, ())
        }
        for model in BASE_MODELS
    }
    output: list[dict] = []
    choices: dict[str, dict[str, object]] = {}
    for entry in sorted(week_entries, key=lambda row: int(row["week"])):
        week = int(entry["week"])
        cutoff = _timestamp(str(entry["issued_at"]))
        selected_by_position: dict[str, tuple[str, str, float | None]] = {}
        for pos in POSITIONS:
            point_mae = {model: [] for model in BASE_MODELS}
            rank_hits = {model: 0 for model in BASE_MODELS}
            rank_selected = {model: 0 for model in BASE_MODELS}
            rank_weeks = {model: 0 for model in BASE_MODELS}
            for model in BASE_MODELS:
                by_prior_week: dict[int, list[tuple[int, float, str]]] = {}
                for (forecast_week, player_id), forecast in indexed[model].items():
                    if forecast_week >= week or forecast["position"] != pos:
                        continue
                    actual = actuals.get((player_id, forecast_week))
                    if (
                        actual is None or actual.position != pos
                        or _timestamp(actual.finalized_at) > cutoff
                    ):
                        continue
                    point_mae[model].append(
                        abs(float(forecast["projected_points"]) - actual.actual_points)
                    )
                    by_prior_week.setdefault(forecast_week, []).append((
                        int(forecast["rank"]), actual.actual_points, player_id
                    ))
                for slate in by_prior_week.values():
                    take = min(top_k, len(slate))
                    if not take:
                        continue
                    predicted = {
                        row[2] for row in sorted(slate, key=lambda row: row[0])[:take]
                    }
                    actual_top = {
                        row[2] for row in sorted(slate, key=lambda row: (-row[1], row[0]))[:take]
                    }
                    rank_hits[model] += len(predicted & actual_top)
                    rank_selected[model] += take
                    rank_weeks[model] += 1

            # Require every candidate to clear the same evidence gate. If a
            # model lacks sufficient history, use the established safe fallback.
            if min((len(values) for values in point_mae.values()), default=0) >= min_point_samples:
                point_model = min(
                    BASE_MODELS,
                    key=lambda model: (mean(point_mae[model]), model),
                )
            else:
                point_model = "dna_position_specialist"
            if min(rank_weeks.values(), default=0) >= min_rank_weeks:
                rank_model = max(
                    BASE_MODELS,
                    key=lambda model: (
                        rank_hits[model] / rank_selected[model] if rank_selected[model] else -1.0,
                        -(mean(point_mae[model]) if point_mae[model] else float("inf")),
                        model,
                    ),
                )
            else:
                rank_model = "dna_adaptive"
            interval_radius = (
                _conformal_radius(point_mae[point_model], interval_coverage)
                if len(point_mae[point_model]) >= min_interval_samples else None
            )
            selected_by_position[pos] = (point_model, rank_model, interval_radius)
            choices[f"{week}:{pos}"] = {
                "point_model": point_model,
                "ranking_model": rank_model,
                "interval_model": point_model if interval_radius is not None else "existing_model_interval",
                "interval_coverage_target": interval_coverage if interval_radius is not None else None,
                "interval_sample_count": len(point_mae[point_model]),
            }

        player_ids = sorted({
            player_id for model in BASE_MODELS
            for forecast_week, player_id in indexed[model] if forecast_week == week
        })
        for pos in POSITIONS:
            point_model, rank_model, interval_radius = selected_by_position[pos]
            cohort = []
            for player_id in player_ids:
                point_row = indexed[point_model].get((week, player_id))
                rank_row = indexed[rank_model].get((week, player_id))
                if (
                    point_row is None or rank_row is None
                    or point_row["position"] != pos or rank_row["position"] != pos
                ):
                    continue
                cohort.append((int(rank_row["rank"]), player_id, point_row))
            cohort.sort(key=lambda row: (row[0], row[1]))
            for rank, (_, player_id, point_row) in enumerate(cohort, start=1):
                locked_row = {
                    **dict(point_row),
                    "rank": rank,
                    "model_version": "dna-position-champion-v1",
                    "prediction_key": f"{week}:{pos}:{player_id}:dna-position-champion-v1",
                    "locked": True,
                    "point_model": point_model,
                    "ranking_model": rank_model,
                }
                if interval_radius is not None:
                    center = float(point_row["projected_points"])
                    locked_row["lower_points"] = center - interval_radius
                    locked_row["upper_points"] = center + interval_radius
                    locked_row["interval_calibration"] = f"walk_forward_abs_error_{interval_coverage:.0%}"
                else:
                    locked_row["interval_calibration"] = "uncalibrated_fallback"
                output.append(locked_row)
    return output, choices


def score_meta_ensemble(
    ledger: Sequence[Mapping], actual_results: Sequence[ActualResult]
) -> dict[str, dict]:
    return score_locked_recommendations(ledger, actual_results)


def build_specialist_conformal_ledger(
    specialist_ledger: Sequence[Mapping],
    actual_results: Sequence[ActualResult],
    week_entries: Sequence[Mapping],
    *,
    min_interval_samples: int = 30,
    interval_coverage: float = 0.80,
) -> list[dict]:
    """Keep specialist point forecasts unchanged while conformal-calibrating intervals.

    Only absolute errors from earlier specialist forecasts whose actual outcomes
    were final by the target cutoff may determine the interval radius. This
    isolates uncertainty calibration from point-model selection.
    """
    if min_interval_samples < 1 or not 0 < interval_coverage < 1:
        raise ValueError("invalid interval sample gate or coverage")
    indexed: dict[int, list[Mapping]] = {}
    for row in specialist_ledger:
        indexed.setdefault(int(row["week"]), []).append(row)
    actuals = {
        (row.player_id, row.week): row
        for row in actual_results if row.final
    }
    output: list[dict] = []
    for entry in sorted(week_entries, key=lambda item: int(item["week"])):
        week = int(entry["week"])
        cutoff = _timestamp(str(entry["issued_at"]))
        radii: dict[str, float | None] = {}
        counts: dict[str, int] = {}
        for position in POSITIONS:
            errors = []
            for prior_week, forecasts in indexed.items():
                if prior_week >= week:
                    continue
                for forecast in forecasts:
                    if str(forecast["position"]) != position:
                        continue
                    actual = actuals.get((str(forecast["player_id"]), prior_week))
                    if (
                        actual is not None and actual.position == position
                        and _timestamp(actual.finalized_at) <= cutoff
                    ):
                        errors.append(abs(
                            float(forecast["projected_points"]) - actual.actual_points
                        ))
            counts[position] = len(errors)
            radii[position] = (
                _conformal_radius(errors, interval_coverage)
                if len(errors) >= min_interval_samples else None
            )
        for original in indexed.get(week, ()):
            row = dict(original)
            position = str(row["position"])
            radius = radii[position]
            prediction = float(row["projected_points"])
            if radius is not None:
                row["lower_points"] = min(prediction, prediction - radius)
                row["upper_points"] = max(prediction, prediction + radius)
                row["interval_calibration"] = f"specialist_split_conformal_{interval_coverage:.0%}"
            else:
                row["interval_calibration"] = "uncalibrated_specialist_fallback"
            row["interval_sample_count"] = counts[position]
            row["model_version"] = "dna-position-specialist-conformal-v1"
            row["prediction_key"] = (
                f"{week}:{position}:{row['player_id']}:dna-position-specialist-conformal-v1"
            )
            row["locked"] = True
            output.append(row)
    return output
