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
    generate_simple_recommendations,
    lock_recommendations,
    prior_week_history,
    score_locked_recommendations,
)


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
    ledger = []
    week_reports = {}
    for week_entry in sorted(weeks, key=lambda row: int(row["week"])):
        week = int(week_entry["week"])
        issued_at = str(week_entry["issued_at"])
        players = week_entry["players"]
        history = prior_week_history(actual_results, target_week=week, as_of=issued_at)
        projections = generate_simple_recommendations(
            players,
            week=week,
            issued_at=issued_at,
            model_version="dna-transparent-rolling-baseline-v1",
            scoring_format=scoring_format,
            prior_points=history,
        )
        kickoff_by_player = {
            str(player["player_id"]): str(player["kickoff_at"]) for player in players
        }
        locked = lock_recommendations(
            projections, week=week, kickoff_by_player=kickoff_by_player
        )
        ledger.extend(dict(row) for row in locked)
        # Adjudicate only this week after the forecast has been locked.
        week_actuals = [row for row in actual_results if row.week == week]
        week_reports[str(week)] = score_locked_recommendations(locked, week_actuals)

    return {
        "status": "completed_baseline_replay",
        "season": season,
        "scoring_format": scoring_format,
        "model_version": "dna-transparent-rolling-baseline-v1",
        "week_count": len(weeks),
        "recommendation_count": len(ledger),
        "position_scorecards": score_locked_recommendations(ledger, actual_results),
        "weekly_position_scorecards": week_reports,
        "ledger": ledger,
        "limitations": [
            "This is the transparent rolling baseline, not the integrated D.N.A. decision engine.",
            "Historical player eligibility and pre-kickoff timestamps must be independently verified.",
            "Historical injury, odds, weather and depth-chart features are excluded unless archived in the input.",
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
        "recommendation_count": result["recommendation_count"],
        "position_scorecards": result["position_scorecards"],
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
