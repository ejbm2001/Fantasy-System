"""Run the position-specific meta-ensemble challenger against the blind input."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from dna.blind_backtest import ActualResult, score_locked_recommendations
from dna.position_meta_ensemble import build_meta_ensemble_ledger
from run_blind_backtest import run as run_base, score_flex_pool


def run(
    payload: dict,
    *,
    base_report: dict | None = None,
    min_samples: int = 20,
    skill_share: float = 0.5,
) -> dict:
    # Reuse the immutable base-model replay artifact in CI; only recompute when
    # the runner is invoked independently.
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
    ledger, weights = build_meta_ensemble_ledger(
        base["ledgers"], actuals, payload["weeks"],
        min_samples=min_samples, skill_share=skill_share,
    )
    scorecards = score_locked_recommendations(ledger, actuals)
    scorecards["FLEX"] = score_flex_pool(ledger, actuals)
    return {
        "status": "completed_walk_forward_meta_ensemble",
        "season": int(payload["season"]),
        "week_count": len(payload["weeks"]),
        "actual_result_count": len(actuals),
        "model": "dna_position_meta_ensemble_v1",
        "min_prior_samples_per_model_position": min_samples,
        "skill_weight_share": skill_share,
        "model_scorecards": scorecards,
        "base_model_scorecards": base["model_scorecards"],
        "weights_by_week_and_position": weights,
        "ledger": ledger,
        "methodology": [
            "Each position learns separate model weights from only earlier finalized forecast errors.",
            "Weights shrink 50% toward equal weighting to limit small-sample overfit.",
            "Minimum history gate defaults to 20 prior errors per model for that position.",
            "Point accuracy is scored separately from ranking quality.",
            "Ranking signal blends the adaptive and position-specialist rankings; it does not alter point projections.",
            "This is an experimental challenger, not a production promotion.",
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
        "model_scorecards": result["model_scorecards"],
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
