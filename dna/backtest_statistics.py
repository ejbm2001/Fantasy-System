"""Paired week-cluster bootstrap for leakage-safe model comparisons.

Resampling whole weekly slates preserves within-week dependence and ensures each
candidate is compared with its baseline on the same eligible player cohort.
"""
from __future__ import annotations

import random
from collections.abc import Mapping, Sequence
from math import floor
from statistics import mean

from dna.blind_backtest import ActualResult

DEFAULT_POSITIONS = ("QB", "RB", "WR", "TE", "K", "DEF", "FLEX")


def _percentile(values: Sequence[float], probability: float) -> float:
    ordered = sorted(values)
    if not ordered:
        raise ValueError("percentile requires values")
    index = max(0, min(len(ordered) - 1, floor(probability * (len(ordered) - 1))))
    return ordered[index]


def _weekly_metrics(
    ledger: Sequence[Mapping],
    actuals: Mapping[tuple[str, int], ActualResult],
    *,
    position: str,
    week: int,
    top_k: int,
    allowed_ids: set[str] | None = None,
) -> tuple[float, float] | None:
    rows = []
    for forecast in ledger:
        if int(forecast["week"]) != week:
            continue
        player_id = str(forecast["player_id"])
        if allowed_ids is not None and player_id not in allowed_ids:
            continue
        actual = actuals.get((player_id, week))
        if actual is None or actual.position != str(forecast["position"]):
            continue
        if position == "FLEX":
            if actual.position not in {"RB", "WR", "TE"}:
                continue
        elif actual.position != position:
            continue
        rows.append((
            player_id,
            float(forecast["projected_points"]),
            actual.actual_points,
            int(forecast.get("rank", 10**9)),
        ))
    if not rows:
        return None
    mae = mean(abs(projected - actual) for _, projected, actual, _ in rows)
    take = min(top_k, len(rows))
    if position == "FLEX":
        predicted = {
            row[0] for row in sorted(rows, key=lambda row: (-row[1], row[0]))[:take]
        }
    else:
        predicted = {
            row[0] for row in sorted(rows, key=lambda row: (row[3], row[0]))[:take]
        }
    actual_top = {
        row[0] for row in sorted(rows, key=lambda row: (-row[2], row[0]))[:take]
    }
    return mae, len(predicted & actual_top) / take


def paired_week_cluster_bootstrap(
    ledgers: Mapping[str, Sequence[Mapping]],
    actual_results: Sequence[ActualResult],
    *,
    baseline_model: str = "dna_position_specialist",
    candidate_models: Sequence[str] = ("dna_adaptive", "dna_meta_ensemble", "dna_position_champion"),
    positions: Sequence[str] = DEFAULT_POSITIONS,
    top_k: int = 12,
    bootstrap_samples: int = 4000,
    min_weeks: int = 8,
    seed: int = 20261230,
) -> dict:
    """Estimate paired candidate-minus-baseline differences by resampling full weeks."""
    if top_k < 1 or bootstrap_samples < 100 or min_weeks < 2:
        raise ValueError("top_k, bootstrap_samples, and min_weeks are below safe limits")
    required_models = (baseline_model, *candidate_models)
    missing = [name for name in required_models if name not in ledgers]
    if missing:
        raise ValueError(f"missing model ledgers: {', '.join(missing)}")
    actuals = {
        (row.player_id, row.week): row
        for row in actual_results if row.final
    }
    rng = random.Random(seed)
    comparisons: dict[str, dict] = {}
    for position in positions:
        comparisons[position] = {}
        for candidate in candidate_models:
            baseline_by_week = {
                (int(row["week"]), str(row["player_id"])): row
                for row in ledgers[baseline_model]
            }
            candidate_by_week = {
                (int(row["week"]), str(row["player_id"])): row
                for row in ledgers[candidate]
            }
            common_weeks = sorted({
                week for week, _ in baseline_by_week
            } & {week for week, _ in candidate_by_week})
            mae_deltas: list[float] = []
            rank_deltas: list[float] = []
            evaluated_weeks: list[int] = []
            common_player_counts: dict[str, int] = {}
            for week in common_weeks:
                base_ids = {
                    player_id for (row_week, player_id), row in baseline_by_week.items()
                    if row_week == week and (
                        position == "FLEX" and row["position"] in {"RB", "WR", "TE"}
                        or position != "FLEX" and row["position"] == position
                    )
                }
                cand_ids = {
                    player_id for (row_week, player_id), row in candidate_by_week.items()
                    if row_week == week and (
                        position == "FLEX" and row["position"] in {"RB", "WR", "TE"}
                        or position != "FLEX" and row["position"] == position
                    )
                }
                common_ids = base_ids & cand_ids
                base_metrics = _weekly_metrics(
                    ledgers[baseline_model], actuals, position=position,
                    week=week, top_k=top_k, allowed_ids=common_ids,
                )
                candidate_metrics = _weekly_metrics(
                    ledgers[candidate], actuals, position=position,
                    week=week, top_k=top_k, allowed_ids=common_ids,
                )
                if base_metrics is None or candidate_metrics is None:
                    continue
                mae_deltas.append(candidate_metrics[0] - base_metrics[0])
                rank_deltas.append(candidate_metrics[1] - base_metrics[1])
                evaluated_weeks.append(week)
                common_player_counts[str(week)] = len(common_ids)
            if len(evaluated_weeks) < min_weeks:
                comparisons[position][candidate] = {
                    "status": "insufficient_weekly_holdout",
                    "baseline_model": baseline_model,
                    "candidate_model": candidate,
                    "evaluated_week_count": len(evaluated_weeks),
                    "minimum_week_count": min_weeks,
                    "evaluated_weeks": evaluated_weeks,
                    "common_player_counts": common_player_counts,
                    "interpretation": "No promotion decision can be supported by this sample.",
                }
                continue
            mae_boot = [
                mean(rng.choice(mae_deltas) for _ in mae_deltas)
                for _ in range(bootstrap_samples)
            ]
            rank_boot = [
                mean(rng.choice(rank_deltas) for _ in rank_deltas)
                for _ in range(bootstrap_samples)
            ]
            comparisons[position][candidate] = {
                "status": "paired_week_cluster_bootstrap_evaluated",
                "baseline_model": baseline_model,
                "candidate_model": candidate,
                "evaluated_week_count": len(evaluated_weeks),
                "evaluated_weeks": evaluated_weeks,
                "common_player_counts": common_player_counts,
                "mae_delta_candidate_minus_baseline": round(mean(mae_deltas), 6),
                "mae_delta_95_ci": [
                    round(_percentile(mae_boot, 0.025), 6),
                    round(_percentile(mae_boot, 0.975), 6),
                ],
                "probability_candidate_lower_mae": round(
                    sum(value < 0 for value in mae_boot) / bootstrap_samples, 4
                ),
                "top_k_hit_rate_delta_candidate_minus_baseline": round(mean(rank_deltas), 6),
                "top_k_hit_rate_delta_95_ci": [
                    round(_percentile(rank_boot, 0.025), 6),
                    round(_percentile(rank_boot, 0.975), 6),
                ],
                "probability_candidate_higher_top_k_hit_rate": round(
                    sum(value > 0 for value in rank_boot) / bootstrap_samples, 4
                ),
                "bootstrap_samples": bootstrap_samples,
                "seed": seed,
                "resampling_unit": "whole_week",
                "player_cohort": "intersection_of_baseline_and_candidate_with_final_actuals",
                "promotion_guardrail": (
                    "Exploratory only: require untouched future holdout, adequate sample, "
                    "no material regression in the other metric, and independent review."
                ),
            }
    return {
        "method": "paired_week_cluster_bootstrap",
        "baseline_model": baseline_model,
        "top_k": top_k,
        "minimum_weeks": min_weeks,
        "comparisons": comparisons,
        "guardrails": [
            "Candidate and baseline use the exact same players each week.",
            "Whole weeks, not individual players, are resampled to preserve slate dependence.",
            "Confidence intervals describe this historical sample and do not establish future performance.",
            "A candidate is not promoted from this test alone.",
        ],
    }
