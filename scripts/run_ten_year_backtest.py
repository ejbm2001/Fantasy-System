"""Run the annual-reset 2016-2026 chronological fantasy backtest."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

try:
    from scripts.run_five_year_backtest import run_five_year
except ModuleNotFoundError:  # direct script execution puts scripts/ on sys.path
    from run_five_year_backtest import run_five_year


def run_ten_year(payload: dict) -> dict:
    if int(payload.get("first_test_season", 0)) != 2016:
        raise ValueError("expected first_test_season=2016")
    if int(payload.get("last_test_season", 0)) != 2026:
        raise ValueError("expected last_test_season=2026")
    seasons = payload.get("seasons", [])
    observed = [int(row["season"]) for row in seasons]
    if observed != list(range(2016, 2027)):
        raise ValueError(f"expected contiguous seasons 2016-2026; got {observed}")
    result = run_five_year(payload)
    result["status"] = "2016_2026_multi_season_walk_forward_complete"
    result["tested_seasons"] = observed
    result["completed_historical_seasons"] = list(range(2016, 2026))
    result["partial_current_season"] = 2026
    result["pooled_2016_2026_scorecards"] = result.pop("pooled_five_year_scorecards")
    result["pooled_model_comparison_vs_preseason"] = result.pop(
        "pooled_model_comparison_vs_preseason"
    )
    result["year_to_year_consistency"] = result.pop("year_to_year_consistency")
    result["limitations"] = [
        *result.get("limitations", []),
        "The 2016-2026 cohort contains ten completed historical seasons plus 2026-to-date; 2026 is partial.",
        "Historical weekly roster snapshots are not exact timestamped waiver/player-pool records.",
        "Kickoff+6h is an estimated finality rule, not a verified source publication timestamp.",
        "No timestamp-complete historical injury, weather, odds, depth-chart, transaction or opponent-roster feeds are available in this replay.",
        "Results measure player projections/rankings, not matchup win probability, lineup regret, waiver success or championships.",
    ]
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    payload = json.loads(args.input.read_text(encoding="utf-8"))
    result = run_ten_year(payload)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps({
        "status": result["status"],
        "tested_seasons": result["tested_seasons"],
        "completed_historical_seasons": result["completed_historical_seasons"],
        "partial_current_season": result["partial_current_season"],
        "pooled_2016_2026_scorecards": result["pooled_2016_2026_scorecards"],
        "year_to_year_consistency": result["year_to_year_consistency"],
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
