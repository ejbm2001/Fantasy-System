"""Run a chronological, leakage-safe baseline replay from archived inputs.

Input JSON is intentionally explicit: each week must provide the players who
were eligible before kickoff, their preseason prior, a pre-kickoff timestamp,
and the kickoff time. Actuals are kept separate and are joined only after the
week's recommendation ledger has been locked.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from dna.blind_backtest import (
    ActualResult,
    generate_adaptive_recommendations,
    generate_ewma_recommendations,
    generate_calibrated_recommendations,
    generate_position_specialist_recommendations,
    generate_simple_recommendations,
    lock_recommendations,
    prior_projection_errors,
    prior_week_history,
    score_locked_recommendations,
)



def score_flex_pool(ledger, results, *, top_k=12):
    """Score a pooled RB/WR/TE flex ranking separately from positional ranks."""
    actuals = {(row.player_id, row.week): row for row in results if row.final}
    by_week = {}
    errors = []
    interval_hits = []
    interval_widths = []
    for forecast in ledger:
        if forecast["position"] not in {"RB", "WR", "TE"}:
            continue
        actual = actuals.get((forecast["player_id"], forecast["week"]))
        if actual is None or actual.position not in {"RB", "WR", "TE"}:
            continue
        by_week.setdefault(actual.week, []).append((
            float(forecast["projected_points"]), actual.actual_points,
            str(forecast["player_id"]),
        ))
        errors.append(float(forecast["projected_points"]) - actual.actual_points)
        lower = float(forecast.get("lower_points", forecast["projected_points"]))
        upper = float(forecast.get("upper_points", forecast["projected_points"]))
        interval_hits.append(lower <= actual.actual_points <= upper)
        interval_widths.append(upper - lower)
    selected = hits = 0
    for rows in by_week.values():
        take = min(top_k, len(rows))
        predicted = {row[2] for row in sorted(rows, key=lambda row: (-row[0], row[2]))[:take]}
        actual_top = {row[2] for row in sorted(rows, key=lambda row: (-row[1], row[2]))[:take]}
        selected += take
        hits += len(predicted & actual_top)
    return {
        "n": len(errors),
        "mae": sum(abs(value) for value in errors) / len(errors) if errors else None,
        "rmse": (sum(value * value for value in errors) / len(errors)) ** 0.5 if errors else None,
        "bias": sum(errors) / len(errors) if errors else None,
        "prediction_interval_coverage": (
            sum(interval_hits) / len(interval_hits) if interval_hits else None
        ),
        "mean_prediction_interval_width": (
            sum(interval_widths) / len(interval_widths) if interval_widths else None
        ),
        "top_12_actual_top_12_hit_rate": hits / selected if selected else None,
        "weeks_scored": len(by_week),
        "scope": "pooled RB/WR/TE player ranking; not a roster-constrained lineup optimizer",
    }

def run(payload: dict) -> dict:
    season = int(payload["season"])
    scoring_format = str(payload.get("scoring_format", "PPR"))
    weeks = payload["weeks"]
    actual_results = [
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
    model_ledgers = {
        "preseason_only": [],
        "rolling_mean": [],
        "dna_adaptive": [],
        "dna_ewma": [],
        "dna_calibrated": [],
        "dna_position_specialist": [],
    }
    weekly_reports = {name: {} for name in model_ledgers}
    for week_entry in sorted(weeks, key=lambda row: int(row["week"])):
        week = int(week_entry["week"])
        issued_at = str(week_entry["issued_at"])
        players = week_entry["players"]
        position_histories = {
            position: prior_week_history(
                actual_results, target_week=week, as_of=issued_at, position=position
            )
            for position in ("QB", "RB", "WR", "TE", "K", "DEF")
        }
        history = {
            str(player["player_id"]): position_histories.get(
                str(player["position"]), {}
            ).get(str(player["player_id"]), ())
            for player in players
        }
        calibrated_errors = prior_projection_errors(
            model_ledgers["dna_calibrated"], actual_results,
            target_week=week, as_of=issued_at,
        )
        specialist_errors = prior_projection_errors(
            model_ledgers["dna_position_specialist"], actual_results,
            target_week=week, as_of=issued_at,
        )
        model_projections = {
            "preseason_only": generate_simple_recommendations(
                players, week=week, issued_at=issued_at,
                model_version="preseason-only-v1", scoring_format=scoring_format,
                prior_points={},
            ),
            "rolling_mean": generate_simple_recommendations(
                players, week=week, issued_at=issued_at,
                model_version="transparent-rolling-mean-v1", scoring_format=scoring_format,
                prior_points=history,
            ),
            "dna_ewma": generate_ewma_recommendations(
                players, week=week, issued_at=issued_at,
                model_version="dna-ewma-recency-v1", scoring_format=scoring_format,
                prior_points=history, decay=0.70, prior_strength=5.0,
            ),
            "dna_adaptive": generate_adaptive_recommendations(
                players, week=week, issued_at=issued_at,
                model_version="dna-adaptive-shrinkage-v1", scoring_format=scoring_format,
                prior_points=history,
            ),
            "dna_calibrated": generate_calibrated_recommendations(
                players, week=week, issued_at=issued_at,
                model_version="dna-position-calibrated-v1",
                scoring_format=scoring_format, prior_points=history,
                prior_errors_by_position=calibrated_errors,
                shrinkage=0.25, min_bias_samples=20,
            ),
            "dna_position_specialist": generate_position_specialist_recommendations(
                players, week=week, issued_at=issued_at,
                model_version="dna-position-specialist-v1",
                scoring_format=scoring_format, prior_points=history,
                prior_errors_by_position=specialist_errors,
                shrinkage=0.25, min_bias_samples=20,
                defense_weight_cap=float(payload.get("defense_weight_cap", 0.30)),
                defense_prior_smoothing=float(payload.get("defense_prior_smoothing", 8.0)),
            ),
        }
        kickoff_by_player = {
            str(player["player_id"]): str(player["kickoff_at"]) for player in players
        }
        week_actuals = [row for row in actual_results if row.week == week]
        for model_name, projections in model_projections.items():
            locked = lock_recommendations(
                projections, week=week, kickoff_by_player=kickoff_by_player
            )
            model_ledgers[model_name].extend(dict(row) for row in locked)
            weekly_reports[model_name][str(week)] = score_locked_recommendations(
                locked, week_actuals
            )
            weekly_reports[model_name][str(week)]["FLEX"] = score_flex_pool(
                locked, week_actuals
            )

    scorecards = {
        name: score_locked_recommendations(ledger, actual_results)
        for name, ledger in model_ledgers.items()
    }
    for name, ledger in model_ledgers.items():
        scorecards[name]["FLEX"] = score_flex_pool(ledger, actual_results)
    comparison = {}
    for position in ("QB", "RB", "WR", "TE", "K", "DEF", "FLEX"):
        preseason = scorecards["preseason_only"][position]
        adaptive = scorecards["dna_adaptive"][position]
        ewma = scorecards["dna_ewma"][position]
        calibrated = scorecards["dna_calibrated"][position]
        specialist = scorecards["dna_position_specialist"][position]
        rolling = scorecards["rolling_mean"][position]
        comparison[position] = {
            "sample_size_matches": (
                preseason["n"] == adaptive["n"] == ewma["n"] == rolling["n"] == calibrated["n"] == specialist["n"]
            ),
            "ewma_mae_delta_vs_preseason": (
                ewma["mae"] - preseason["mae"]
                if ewma["mae"] is not None and preseason["mae"] is not None else None
            ),
            "ewma_mae_delta_vs_adaptive": (
                ewma["mae"] - adaptive["mae"]
                if ewma["mae"] is not None and adaptive["mae"] is not None else None
            ),
            "ewma_top12_hit_rate_delta_vs_adaptive": (
                ewma["top_12_actual_top_12_hit_rate"] - adaptive["top_12_actual_top_12_hit_rate"]
                if ewma["top_12_actual_top_12_hit_rate"] is not None
                and adaptive["top_12_actual_top_12_hit_rate"] is not None else None
            ),
            "adaptive_mae_delta_vs_preseason": (
                adaptive["mae"] - preseason["mae"]
                if adaptive["mae"] is not None and preseason["mae"] is not None else None
            ),
            "adaptive_rmse_delta_vs_preseason": (
                adaptive["rmse"] - preseason["rmse"]
                if adaptive["rmse"] is not None and preseason["rmse"] is not None else None
            ),
            "adaptive_top12_hit_rate_delta_vs_preseason": (
                adaptive["top_12_actual_top_12_hit_rate"]
                - preseason["top_12_actual_top_12_hit_rate"]
                if adaptive["top_12_actual_top_12_hit_rate"] is not None
                and preseason["top_12_actual_top_12_hit_rate"] is not None else None
            ),
            "rolling_mae_delta_vs_preseason": (
                rolling["mae"] - preseason["mae"]
                if rolling["mae"] is not None and preseason["mae"] is not None else None
            ),
            "calibrated_mae_delta_vs_preseason": (
                calibrated["mae"] - preseason["mae"]
                if calibrated["mae"] is not None and preseason["mae"] is not None else None
            ),
            "calibrated_mae_delta_vs_rolling_mean": (
                calibrated["mae"] - rolling["mae"]
                if calibrated["mae"] is not None and rolling["mae"] is not None else None
            ),
            "calibrated_top12_hit_rate_delta_vs_rolling_mean": (
                calibrated["top_12_actual_top_12_hit_rate"]
                - rolling["top_12_actual_top_12_hit_rate"]
                if calibrated["top_12_actual_top_12_hit_rate"] is not None
                and rolling["top_12_actual_top_12_hit_rate"] is not None else None
            ),
            "specialist_mae_delta_vs_preseason": (
                specialist["mae"] - preseason["mae"]
                if specialist["mae"] is not None and preseason["mae"] is not None else None
            ),
            "specialist_mae_delta_vs_calibrated": (
                specialist["mae"] - calibrated["mae"]
                if specialist["mae"] is not None and calibrated["mae"] is not None else None
            ),
        }
    return {
        "status": "completed_walk_forward_replay",
        "season": season,
        "scoring_format": scoring_format,
        "week_count": len(weeks),
        "actual_result_count": len(actual_results),
        "coverage": payload.get("coverage", {}),
        "source_manifest": payload.get("data_manifest", {}),
        "methodology_notes": payload.get("methodology_notes", []),
        "recommendation_count_per_model": {
            name: len(ledger) for name, ledger in model_ledgers.items()
        },
        "model_scorecards": scorecards,
        "model_comparison_vs_preseason": comparison,
        "weekly_position_scorecards": weekly_reports,
        "ledgers": model_ledgers,
        "limitations": [
            "D.N.A. adaptive, position-calibrated and position-specialist are transparent experimental models, not the full production intelligence ensemble.",
            "Position calibration uses only prior forecast errors whose actual results were final by that week's cutoff.",
            "The defense specialist uses a conservative preseason-weighted trend update; it is an exploratory challenger pending future-week holdout validation.",
            "The preseason-only and rolling-mean models are frozen comparators.",
            "Historical player eligibility and pre-kickoff timestamps must be independently verified.",
            "Historical injury, odds, weather and depth-chart features are included only when timestamped snapshots are supplied.",
            "Only final actual results are scored; provisional rows remain unresolved.",
        ],
    }



def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    payload = json.loads(args.input.read_text(encoding="utf-8"))
    result = run(payload)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps({
        "status": result["status"],
        "season": result["season"],
        "week_count": result["week_count"],
        "actual_result_count": result["actual_result_count"],
        "recommendation_count_per_model": result["recommendation_count_per_model"],
        "model_scorecards": result["model_scorecards"],
        "model_comparison_vs_preseason": result["model_comparison_vs_preseason"],
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
