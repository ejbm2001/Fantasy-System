"""One-shot Yahoo schedule shadow check using runtime-only OAuth credentials."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dna.yahoo_api import YahooFantasyScheduleClient


def main() -> int:
    token = os.environ.get("YAHOO_ACCESS_TOKEN", "")
    league_key = os.environ.get("YAHOO_LEAGUE_KEY", "")
    team_ids = [value.strip() for value in os.environ.get("YAHOO_TEAM_IDS", "").split(",") if value.strip()]
    weeks = [int(value.strip()) for value in os.environ.get("YAHOO_WEEKS", "").split(",") if value.strip()]
    if not token or not league_key or not team_ids or not weeks:
        print(
            "Required runtime environment: YAHOO_ACCESS_TOKEN, YAHOO_LEAGUE_KEY, "
            "YAHOO_TEAM_IDS (comma-separated), YAHOO_WEEKS (comma-separated).",
            file=sys.stderr,
        )
        return 2

    team_keys = [f"{league_key}.t.{team_id}" for team_id in team_ids]
    result = YahooFantasyScheduleClient(token).fetch_team_matchups(league_key, team_keys, weeks)
    print(json.dumps({
        "complete": result.complete,
        "requested_team_keys": result.requested_team_keys,
        "teams_with_response": result.teams_with_response,
        "missing_team_responses": result.missing_team_responses,
        "unmatched_team_keys": result.unmatched_team_keys,
        "conflicts": result.conflicts,
        "matchups": [
            {"week": row.week, "matchup_id": row.matchup_id,
             "team_keys": [row.home_team_key, row.away_team_key]}
            for row in result.matchups
        ],
    }, indent=2))
    return 0 if result.complete else 1


if __name__ == "__main__":
    raise SystemExit(main())
