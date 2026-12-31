"""Run independent annual walk-forward models and pooled five-year scorecards."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from dna.blind_backtest import ActualResult, score_locked_recommendations
from dna.position_meta_ensemble import (
    build_meta_ensemble_ledger,
    build_position_champion_ledger,
    build_specialist_conformal_ledger,
)

try:
    from .run_blind_backtest import run, score_flex_pool
except ImportError:  # direct script execution puts scripts/ on sys.path
    from run_blind_backtest import run, score_flex_pool


def _actuals(rows: list[dict], season: int | None = None) -> list[ActualResult]:
    """Build local-season outcomes for training, or disjoint keys for pooled scoring."""
    return [
        ActualResult(
            player_id=str(row["player_id"]),
            position=str(row["position"]),
            week=(season * 100 + int(row["week"])) if season is not None else int(row["week"]),
            actual_points=float(row["actual_points"]),
            finalized_at=str(row["finalized_at"]),
            source=str(row["source"]),
            final=bool(row.get("final", True)),
        )
        for row in rows
    ]


def _score_ledger(ledger: list[dict], actuals: list[ActualResult]) -> dict:
    scores = score_locked_recommendations(ledger, actuals)
    scores["FLEX"] = score_flex_pool(ledger, actuals)
    return scores


def combine_years(year_reports: list[dict]) -> dict:
    """Pool yearly ledgers without week/player collisions across seasons."""
    model_names = tuple(year_reports[0]["ledgers"])
    combined_ledgers = {name: [] for name in model_names}
    combined_actuals = []
    for report in year_reports:
        season = int(report["season"])
        combined_actuals.extend(_actuals(report["_actual_results"], season))
        for name in model_names:
            for row in report["ledgers"][name]:
                copy = dict(row)
                raw_week = int(copy["week"])
                prediction_key = copy.get("prediction_key") or (
                    f"{raw_week}:{copy['position']}:{copy['player_id']}:{name}"
                )
                copy["week"] = season * 100 + raw_week
                copy["prediction_key"] = f"{season}:{prediction_key}"
                combined_ledgers[name].append(copy)

    scorecards = {
        name: _score_ledger(ledger, combined_actuals)
        for name, ledger in combined_ledgers.items()
    }

    positions = ("QB", "RB", "WR", "TE", "K", "DEF", "FLEX")
    baseline = scorecards["preseason_only"]
    comparisons = {}
    for name, scorecard in scorecards.items():
        if name == "preseason_only":
            continue
        comparisons[name] = {}
        for position in positions:
            candidate = scorecard[position]
            base = baseline[position]
            comparisons[name][position] = {
                "mae_delta_vs_preseason": (
                    candidate["mae"] - base["mae"]
                    if candidate["mae"] is not None and base["mae"] is not None else None
                ),
                "rmse_delta_vs_preseason": (
                    candidate["rmse"] - base["rmse"]
                    if candidate["rmse"] is not None and base["rmse"] is not None else None
                ),
                "top12_hit_rate_delta_vs_preseason": (
                    candidate["top_12_actual_top_12_hit_rate"]
                    - base["top_12_actual_top_12_hit_rate"]
                    if candidate["top_12_actual_top_12_hit_rate"] is not None
                    and base["top_12_actual_top_12_hit_rate"] is not None else None
                ),
                "interval_coverage": candidate["prediction_interval_coverage"],
                "mean_interval_width": candidate["mean_prediction_interval_width"],
            }
    annual = {}
    for position in positions:
        annual[position] = {}
        for name in model_names:
            deltas = []
            if name != "preseason_only":
                for row in year_reports:
                    model_comparisons = row.get("comparison_vs_preseason", {})
                    position_comparison = model_comparisons.get(name, {}).get(position, {})
                    delta = position_comparison.get("mae_delta")
                    if delta is not None:
                        deltas.append(delta)
            annual[position][name] = {
                "seasons_with_lower_mae_than_preseason": sum(value < 0 for value in deltas),
                "seasons_tested": len(deltas),
                "mean_annual_mae_delta": (
                    sum(deltas) / len(deltas) if deltas else None
                ),
            }
    return {
        "pooled_five_year_scorecards": scorecards,
        "pooled_model_comparison_vs_preseason": comparisons,
        "year_to_year_consistency": annual,
        "pooled_recommendation_count_per_model": {
            name: len(rows) for name, rows in combined_ledgers.items()
        },
    }


def run_five_year(payload: dict) -> dict:
    season_reports = []
    for season_payload in sorted(payload["seasons"], key=lambda row: int(row["season"])):
        result = run(season_payload)
        season_actuals = _actuals(season_payload["actual_results"])
        weeks = season_payload["weeks"]

        # Point projection and ranking champions are selected independently.
        # The champion uses only finalized outcomes before each target week's cutoff.
        champion_ledger, champion_choices = build_position_champion_ledger(
            result["ledgers"],
            season_actuals,
            weeks,
            min_point_samples=20,
            min_rank_weeks=4,
            top_k=12,
            min_interval_samples=30,
            interval_coverage=0.80,
        )
        meta_ledger, meta_weights = build_meta_ensemble_ledger(
            result["ledgers"], season_actuals, weeks,
            min_samples=20, skill_share=0.5,
        )
        specialist_conformal_ledger = build_specialist_conformal_ledger(
            result["ledgers"]["dna_position_specialist"], season_actuals, weeks,
            min_interval_samples=30, interval_coverage=0.80,
        )
        result["ledgers"]["dna_position_champion"] = champion_ledger
        result["ledgers"]["dna_meta_ensemble"] = meta_ledger
        result["ledgers"]["dna_position_specialist_conformal"] = specialist_conformal_ledger
        result["position_champion_scorecards"] = _score_ledger(champion_ledger, season_actuals)
        result["meta_ensemble_scorecards"] = _score_ledger(meta_ledger, season_actuals)
        result["specialist_conformal_interval_scorecards"] = _score_ledger(
            specialist_conformal_ledger, season_actuals
        )
        result["position_champion_choices"] = champion_choices
        result["meta_ensemble_weights"] = meta_weights

        # The runner's compact comparison table is keyed by position, not model.
        comparison = {}
        for position, row in result["model_comparison_vs_preseason"].items():
            comparison.setdefault("dna_adaptive", {})[position] = {
                "mae_delta": row["adaptive_mae_delta_vs_preseason"]
            }
            comparison.setdefault("rolling_mean", {})[position] = {
                "mae_delta": row["rolling_mae_delta_vs_preseason"]
            }
            comparison.setdefault("dna_calibrated", {})[position] = {
                "mae_delta": row["calibrated_mae_delta_vs_preseason"]
            }
            comparison.setdefault("dna_position_specialist", {})[position] = {
                "mae_delta": row["specialist_mae_delta_vs_preseason"]
            }
        baseline = result["model_scorecards"]["preseason_only"]
        for model_name, scorecards in (
            ("dna_position_champion", result["position_champion_scorecards"]),
            ("dna_meta_ensemble", result["meta_ensemble_scorecards"]),
            ("dna_position_specialist_conformal", result["specialist_conformal_interval_scorecards"]),
        ):
            comparison[model_name] = {
                position: {
                    "mae_delta": (
                        scorecards[position]["mae"] - baseline[position]["mae"]
                        if scorecards[position]["mae"] is not None
                        and baseline[position]["mae"] is not None else None
                    )
                }
                for position in ("QB", "RB", "WR", "TE", "K", "DEF", "FLEX")
            }
        result["comparison_vs_preseason"] = comparison
        result["_actual_results"] = season_payload["actual_results"]
        season_reports.append(result)

    pooled = combine_years(season_reports)
    public_reports = []
    for report in season_reports:
        public_reports.append({
            key: value for key, value in report.items()
            if key not in {"ledgers", "_actual_results"}
        })
    return {
        "status": "five_season_walk_forward_complete",
        "tested_seasons": [int(row["season"]) for row in season_reports],
        "prior_only_season": int(payload["prior_only_season"]),
        "scoring_format": payload["scoring_format"],
        "source_manifest": payload["data_manifest"],
        "annual_results": public_reports,
        "model_promotion_policy": {
            "point_projection": "position-specialist remains the benchmark; challengers are not promoted automatically",
            "ranking": "tracked separately from point error; adaptive and specialist remain competing champions",
            "uncertainty": "specialist point forecasts retain their values while an independent 80% split-conformal interval challenger uses at least 30 prior finalized errors",
            "holdout": "each season is reset independently; only earlier finalized weeks within that season train selectors",
        },
        **pooled,
        "limitations": payload.get("limitations", []) + [
            "Annual model state resets at the start of each season; preseason priors use only the immediately preceding season.",
            "The tested model families are transparent projection/ranking challengers, not the full production D.N.A. intelligence ensemble.",
            "Historical player eligibility and result finality use documented proxies where exact point-in-time timestamps are unavailable.",
            "A five-season player-point backtest does not establish lineup win-probability, waiver, trade or championship superiority.",
            "Position-champion selection and interval calibration are retrospective walk-forward challengers; no production model is promoted by this replay.",
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    payload = json.loads(args.input.read_text(encoding="utf-8"))
    result = run_five_year(payload)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps({
        "status": result["status"],
        "tested_seasons": result["tested_seasons"],
        "pooled_five_year_scorecards": result["pooled_five_year_scorecards"],
        "pooled_model_comparison_vs_preseason": result["pooled_model_comparison_vs_preseason"],
        "year_to_year_consistency": result["year_to_year_consistency"],
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
