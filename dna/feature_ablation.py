"""Promotion gate for feature-enabled challengers using paired temporal holdouts."""
from __future__ import annotations
from collections.abc import Mapping, Sequence
from dna.backtest_statistics import paired_week_cluster_bootstrap
from dna.blind_backtest import ActualResult

DEFAULT_POSITIONS = ("QB", "RB", "WR", "TE", "K", "DEF", "FLEX")

def evaluate_feature_ablation(
    baseline_ledger: Sequence[Mapping],
    candidate_ledger: Sequence[Mapping],
    actual_results: Sequence[ActualResult],
    *,
    week_to_season: Mapping[int, int],
    baseline_name: str = "baseline",
    candidate_name: str = "feature_candidate",
    positions: Sequence[str] = DEFAULT_POSITIONS,
    top_k: int = 12,
    bootstrap_samples: int = 4000,
    min_weeks: int = 24,
    min_seasons: int = 2,
    max_rank_regression: float = 0.01,
    seed: int = 20261231,
) -> dict:
    """Compare identical player-week cohorts; insufficient evidence always holds."""
    if not week_to_season:
        raise ValueError("week_to_season must identify temporal holdout seasons")
    if min_weeks < 2 or min_seasons < 2 or not 0 <= max_rank_regression <= 1:
        raise ValueError("invalid temporal sample or ranking non-regression policy")
    if baseline_name == candidate_name:
        raise ValueError("baseline and candidate names must differ")
    ledgers = {baseline_name: list(baseline_ledger), candidate_name: list(candidate_ledger)}
    bootstrap = paired_week_cluster_bootstrap(
        ledgers, actual_results, baseline_model=baseline_name,
        candidate_models=(candidate_name,), positions=positions, top_k=top_k,
        bootstrap_samples=bootstrap_samples, min_weeks=min_weeks, seed=seed,
    )
    outcomes = {}
    for position in positions:
        result = bootstrap["comparisons"][position][candidate_name]
        weeks = result.get("evaluated_weeks", [])
        seasons = sorted({int(week_to_season[week]) for week in weeks if week in week_to_season})
        missing = sorted(set(weeks) - set(week_to_season))
        eligible = (
            result.get("status") == "paired_week_cluster_bootstrap_evaluated"
            and len(weeks) >= min_weeks and len(seasons) >= min_seasons and not missing
        )
        if not eligible:
            outcomes[position] = {
                "status": "hold_insufficient_temporal_evidence",
                "evaluated_week_count": len(weeks),
                "evaluated_season_count": len(seasons),
                "evaluated_seasons": seasons,
                "missing_season_mapping_weeks": missing,
                "promotion_eligible": False,
            }
            continue
        mae_ci = result["mae_delta_95_ci"]
        rank_ci = result["top_k_hit_rate_delta_95_ci"]
        mae_pass = mae_ci[1] < 0
        ranking_pass = rank_ci[0] >= -max_rank_regression
        outcomes[position] = {
            **result,
            "evaluated_seasons": seasons,
            "mae_improvement_confirmed": mae_pass,
            "ranking_non_regression_confirmed": ranking_pass,
            "promotion_eligible": bool(mae_pass and ranking_pass),
            "status": "promotion_candidate_pass" if mae_pass and ranking_pass else "hold_no_confirmed_joint_improvement",
        }
    return {
        "method": "paired_week_cluster_bootstrap_feature_ablation",
        "baseline_model": baseline_name,
        "candidate_model": candidate_name,
        "minimum_weeks": min_weeks,
        "minimum_seasons": min_seasons,
        "maximum_allowed_top_k_regression": max_rank_regression,
        "positions": outcomes,
        "overall_promotion_eligible": bool(outcomes) and all(
            item["promotion_eligible"] for item in outcomes.values()
        ),
        "policy": [
            "Compare on identical player-week cohorts.",
            "Resample complete weeks to preserve slate dependence.",
            "Require multiple untouched seasons; insufficient evidence means hold.",
            "Require a 95% MAE interval below zero and a ranking non-regression interval.",
            "This gate does not validate licensing, timestamps, causal interpretation or live feed correctness.",
            "A pass is necessary but not sufficient; later untouched live shadow validation and independent review remain required.",
        ],
    }
