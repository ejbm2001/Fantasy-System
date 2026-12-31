"""Run position-specific ensemble challengers and statistical comparisons."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from dna.backtest_statistics import paired_week_cluster_bootstrap
from dna.blind_backtest import ActualResult, score_locked_recommendations
from dna.position_meta_ensemble import (
    build_meta_ensemble_ledger,
    build_position_champion_ledger,
    build_specialist_conformal_ledger,
)
from run_blind_backtest import run as run_base, score_flex_pool


def run(
    payload: dict,
    *,
    base_report: dict | None = None,
    min_samples: int = 20,
    skill_share: float = 0.5,
) -> dict:
    base = base_report if base_report is not None else run_base(payload)
    actuals = [
        ActualResult(
            player_id=str(row["player_id"]),
            position=str(row["position"]),
            week=int(row["week"]),
            actual_points=float(row["actual_points"]),
            finalized_at=str(row["finalized_at"]),
            source=str(row["source"]),
            final=bool(row.get("final", True)),
        )
        for row in payload["actual_results"]
    ]
    meta_ledger, weights = build_meta_ensemble_ledger(
        base["ledgers"], actuals, payload["weeks"],
        min_samples=min_samples, skill_share=skill_share,
    )
    meta_scores = score_locked_recommendations(meta_ledger, actuals)
    meta_scores["FLEX"] = score_flex_pool(meta_ledger, actuals)

    champion_ledger, champion_choices = build_position_champion_ledger(
        base["ledgers"], actuals, payload["weeks"],
        min_point_samples=min_samples, min_rank_weeks=4, top_k=12,
    )
    champion_scores = score_locked_recommendations(champion_ledger, actuals)
    champion_scores["FLEX"] = score_flex_pool(champion_ledger, actuals)

    specialist_conformal_ledger = build_specialist_conformal_ledger(
        base["ledgers"]["dna_position_specialist"], actuals, payload["weeks"],
        min_interval_samples=30, interval_coverage=0.80,
    )
    specialist_conformal_scores = score_locked_recommendations(
        specialist_conformal_ledger, actuals
    )
    specialist_conformal_scores["FLEX"] = score_flex_pool(
        specialist_conformal_ledger, actuals
    )

    comparison_ledgers = {
        **base["ledgers"],
        "dna_meta_ensemble": meta_ledger,
        "dna_position_champion": champion_ledger,
    }
    statistical_comparison = paired_week_cluster_bootstrap(
        comparison_ledgers,
        actuals,
        baseline_model="dna_position_specialist",
        candidate_models=(
            "dna_adaptive", "dna_calibrated",
            "dna_meta_ensemble", "dna_position_champion",
        ),
        bootstrap_samples=4000,
        min_weeks=8,
        seed=20261230,
    )
    return {
        "status": "completed_walk_forward_position_challengers",
        "season": int(payload["season"]),
        "week_count": len(payload["weeks"]),
        "actual_result_count": len(actuals),
        "meta_ensemble_model": "dna_position_meta_ensemble_v1",
        "meta_ensemble_scorecards": meta_scores,
        "meta_ensemble_weights_by_week_and_position": weights,
        "position_champion_model": "dna_position_champion_v1",
        "position_champion_scorecards": champion_scores,
        "position_champion_choices_by_week_and_position": champion_choices,
        "specialist_conformal_interval_model": "dna-position-specialist-conformal-v1",
        "specialist_conformal_interval_scorecards": specialist_conformal_scores,
        "specialist_conformal_interval_ledger": specialist_conformal_ledger,
        "paired_week_cluster_bootstrap": statistical_comparison,
        "base_model_scorecards": base["model_scorecards"],
        "meta_ensemble_ledger": meta_ledger,
        "position_champion_ledger": champion_ledger,
        "methodology": [
            "Each position learns model reliability from only earlier finalized forecast errors.",
            "The weighted meta-ensemble shrinks skill weights 50% toward equal weighting.",
            "The point champion independently selects the lowest-prior-MAE model after 20 prior results.",
            "The ranking champion independently selects the best prior weekly top-12 hit rate after four scored slates.",
            "All point and ranking selection excludes target-week and later results.",
            "Point accuracy and ranking accuracy are scored separately.",
            "Paired week-cluster bootstrap compares models on the exact intersection of eligible players.",
            "The bootstrap resamples full weeks to preserve within-slate dependence.",
            "The specialist conformal interval challenger preserves the specialist point forecast and calibrates only its intervals from prior finalized absolute errors.",
            "All challengers remain experimental; confidence intervals do not establish future performance.",
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--base-report", type=Path)
    parser.add_argument("--min-samples", type=int, default=20)
    parser.add_argument("--skill-share", type=float, default=0.5)
    args = parser.parse_args()
    base_report = (
        json.loads(args.base_report.read_text(encoding="utf-8"))
        if args.base_report is not None else None
    )
    result = run(
        json.loads(args.input.read_text(encoding="utf-8")),
        base_report=base_report,
        min_samples=args.min_samples,
        skill_share=args.skill_share,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps({
        "status": result["status"],
        "week_count": result["week_count"],
        "actual_result_count": result["actual_result_count"],
        "meta_ensemble_scorecards": result["meta_ensemble_scorecards"],
        "position_champion_scorecards": result["position_champion_scorecards"],
        "paired_week_cluster_bootstrap": result["paired_week_cluster_bootstrap"]["comparisons"],
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
