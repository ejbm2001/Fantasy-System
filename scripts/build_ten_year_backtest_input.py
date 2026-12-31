"""Build the 2016-2026 chronological NFL fantasy replay inputs.

This includes ten completed historical seasons (2016-2025) plus every fully
completed 2026 regular-season week available at build time. 2015 is prior-only
data for the 2016 preseason prior. Historical roster eligibility and result
finality retain the explicit proxy limitations documented in the report.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

try:
    from scripts import build_five_year_backtest_input as source_builder
except ModuleNotFoundError:  # direct script execution puts scripts/ on sys.path
    import build_five_year_backtest_input as source_builder

FIRST_TEST_SEASON = 2016
LAST_TEST_SEASON = 2026
PRIOR_SEASON = FIRST_TEST_SEASON - 1


def build() -> dict:
    source_builder.FIRST_TEST_SEASON = FIRST_TEST_SEASON
    source_builder.LAST_TEST_SEASON = LAST_TEST_SEASON
    source_builder.PRIOR_SEASON = PRIOR_SEASON
    payload = source_builder.build()
    payload["status"] = "2016_2026_multi_season_inputs_built"
    payload["first_test_season"] = FIRST_TEST_SEASON
    payload["last_test_season"] = LAST_TEST_SEASON
    payload["prior_only_season"] = PRIOR_SEASON
    payload["limitations"] = [
        "Ten completed historical seasons (2016-2025) plus completed 2026 regular-season weeks are evaluated.",
        "Weekly roster snapshots are eligibility proxies, not exact point-in-time waiver/player-pool captures.",
        "Kickoff+6h is estimated result finality, not provider publication time.",
        "Historical timestamped injury, weather, betting-market, depth-chart and waiver data are not reconstructed.",
        "This replay evaluates point projections and player rankings, not league-specific win probability or roster-constrained lineup decisions.",
        "2026 includes only fully completed regular-season weeks present in the source snapshot; it is not treated as a completed season.",
        "Annual model state resets each season; each season uses only its immediately preceding season for preseason priors.",
    ]
    return payload


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    payload = build()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(json.dumps({
        "status": payload["status"],
        "first_test_season": payload["first_test_season"],
        "last_test_season": payload["last_test_season"],
        "prior_only_season": payload["prior_only_season"],
        "seasons": {str(item["season"]): item["coverage"] for item in payload["seasons"]},
        "manifest_entries": len(payload["data_manifest"]),
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
