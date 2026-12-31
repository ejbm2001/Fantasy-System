"""Paired, position-specific evaluation for experimental D.N.A. signal challengers.

All comparisons use identical player-week actuals. FLEX is scored separately as a
pooled RB/WR/TE cohort. This module reports evidence; it never promotes a model.
"""
from __future__ import annotations

import random
from collections import defaultdict
from collections.abc import Mapping, Sequence
from math import isfinite, sqrt
from statistics import mean

POSITIONS = ("QB", "RB", "WR", "TE", "K", "DEF", "FLEX")
FLEX_POSITIONS = {"RB", "WR", "TE"}


def _quantile(values: Sequence[float], probability: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, round((len(ordered) - 1) * probability)))
    return float(ordered[index])


def _cohort(position: str, row: Mapping) -> bool:
    actual_position = str(row["position"])
    return (
        actual_position in FLEX_POSITIONS
        if position == "FLEX"
        else actual_position == position
    )


def compare_position_ledgers(
    baseline_ledger: Sequence[Mapping],
    challenger_ledger: Sequence[Mapping],
    actual_results: Sequence[Mapping],
    *,
    top_k: int = 12,
    bootstrap_samples: int = 2000,
    seed: int = 20261231,
) -> dict[str, dict]:
    """Compare challenger to baseline on matched finalized player-week outcomes.

    MAE delta is challenger minus baseline (negative is better). Confidence
    bounds use paired whole-week bootstrap resampling, preserving within-week
    dependence. These bounds describe sampling uncertainty, not model or source
    uncertainty.
    """
    if top_k < 1 or bootstrap_samples < 1:
        raise ValueError("top_k and bootstrap_samples must be positive")

    def index_rows(rows: Sequence[Mapping], label: str, *, finalized_only: bool = False) -> dict:
        indexed = {}
        for row in rows:
            if finalized_only and not bool(row.get("final", True)):
                continue
            key = (str(row["player_id"]), int(row["week"]))
            if key in indexed:
                raise ValueError(f"duplicate {label} player-week key: {key}")
            indexed[key] = row
        return indexed

    actuals = index_rows(actual_results, "actual", finalized_only=True)
    baseline = index_rows(baseline_ledger, "baseline")
    challenger = index_rows(challenger_ledger, "challenger")

    report = {}
    for position in POSITIONS:
        matched = []
        for key in sorted(set(baseline) & set(challenger) & set(actuals)):
            actual = actuals[key]
            if not _cohort(position, actual):
                continue
            base_row, candidate_row = baseline[key], challenger[key]
            if (
                str(base_row["position"]) != str(actual["position"])
                or str(candidate_row["position"]) != str(actual["position"])
            ):
                continue
            observed = float(actual["actual_points"])
            base_prediction = float(base_row["projected_points"])
            candidate_prediction = float(candidate_row["projected_points"])
            if not all(isfinite(value) for value in (observed, base_prediction, candidate_prediction)):
                raise ValueError(f"non-finite points value for matched player-week: {key}")
            matched.append({
                "week": int(actual["week"]),
                "player_id": key[0],
                "actual": observed,
                "baseline": base_prediction,
                "challenger": candidate_prediction,
                "baseline_error": abs(base_prediction - observed),
                "challenger_error": abs(candidate_prediction - observed),
                "base_lower": base_row.get("lower_points"),
                "base_upper": base_row.get("upper_points"),
                "candidate_lower": candidate_row.get("lower_points"),
                "candidate_upper": candidate_row.get("upper_points"),
            })

        by_week: dict[int, list[dict]] = defaultdict(list)
        for row in matched:
            by_week[row["week"]].append(row)
        weeks = sorted(by_week)
        base_errors = [row["baseline_error"] for row in matched]
        candidate_errors = [row["challenger_error"] for row in matched]
        delta = (
            mean(candidate_errors) - mean(base_errors)
            if matched else None
        )

        week_deltas = []
        for week in weeks:
            rows = by_week[week]
            week_deltas.append((
                week,
                sum(row["challenger_error"] - row["baseline_error"] for row in rows),
                len(rows),
            ))

        rng = random.Random(seed + POSITIONS.index(position))
        boot_deltas = []
        if week_deltas:
            for _ in range(bootstrap_samples):
                sampled = [rng.choice(week_deltas) for _ in week_deltas]
                denominator = sum(item[2] for item in sampled)
                if denominator:
                    boot_deltas.append(sum(item[1] for item in sampled) / denominator)

        def rmse(field: str) -> float | None:
            if not matched:
                return None
            return sqrt(mean((row[field] - row["actual"]) ** 2 for row in matched))

        def top_k_hit(field: str) -> float | None:
            if not matched:
                return None
            hits = selected = 0
            for rows in by_week.values():
                take = min(top_k, len(rows))
                predicted = {
                    row["player_id"]
                    for row in sorted(rows, key=lambda item: (-item[field], item["player_id"]))[:take]
                }
                actual_top = {
                    row["player_id"]
                    for row in sorted(rows, key=lambda item: (-item["actual"], item["player_id"]))[:take]
                }
                hits += len(predicted & actual_top)
                selected += take
            return hits / selected if selected else None

        def interval_stats(prefix: str) -> tuple[float | None, float | None]:
            valid = [
                row for row in matched
                if row[f"{prefix}_lower"] is not None and row[f"{prefix}_upper"] is not None
            ]
            if not valid:
                return None, None
            coverage = mean(
                float(row[f"{prefix}_lower"]) <= row["actual"] <= float(row[f"{prefix}_upper"])
                for row in valid
            )
            width = mean(
                float(row[f"{prefix}_upper"]) - float(row[f"{prefix}_lower"])
                for row in valid
            )
            return coverage, width

        base_coverage, base_width = interval_stats("base")
        candidate_coverage, candidate_width = interval_stats("candidate")
        report[position] = {
            "matched_player_weeks": len(matched),
            "weeks_scored": len(weeks),
            "baseline_mae": mean(base_errors) if matched else None,
            "challenger_mae": mean(candidate_errors) if matched else None,
            "mae_delta_challenger_minus_baseline": delta,
            "mae_delta_95pct_paired_week_bootstrap": [
                _quantile(boot_deltas, 0.025),
                _quantile(boot_deltas, 0.975),
            ] if boot_deltas else [None, None],
            "baseline_rmse": rmse("baseline"),
            "challenger_rmse": rmse("challenger"),
            "baseline_top_k_hit_rate": top_k_hit("baseline"),
            "challenger_top_k_hit_rate": top_k_hit("challenger"),
            "baseline_interval_coverage": base_coverage,
            "challenger_interval_coverage": candidate_coverage,
            "baseline_mean_interval_width": base_width,
            "challenger_mean_interval_width": candidate_width,
            "scope": (
                "pooled RB/WR/TE flex cohort"
                if position == "FLEX" else f"{position} only"
            ),
        }
    return report
