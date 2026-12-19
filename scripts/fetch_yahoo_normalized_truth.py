"""Read-only Yahoo normalized truth + schedule coverage smoke check.

Outputs only league configuration summaries, resource hashes, and counts. It
never prints roster names, raw XML, access tokens, or other credential data.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dna.yahoo_api import YahooFantasyReadOnlyClient


def _csv_ints(name: str) -> list[int]:
    values = [item.strip() for item in os.environ.get(name, "").split(",") if item.strip()]
    return [int(item) for item in values]


def main() -> int:
    token = os.environ.get("YAHOO_ACCESS_TOKEN", "")
    league_key = os.environ.get("YAHOO_LEAGUE_KEY", "")
    team_ids = _csv_ints("YAHOO_TEAM_IDS")
    weeks = _csv_ints("YAHOO_WEEKS")
    target_week = int(os.environ.get("YAHOO_TARGET_WEEK", "16"))
    if not token or not league_key or not team_ids or not weeks:
        print(
            "Required runtime environment: YAHOO_ACCESS_TOKEN, YAHOO_LEAGUE_KEY, "
            "YAHOO_TEAM_IDS, YAHOO_WEEKS.",
            file=sys.stderr,
        )
        return 2
    team_keys = tuple(f"{league_key}.t.{team_id}" for team_id in team_ids)
    client = YahooFantasyReadOnlyClient(token)
    truth = client.fetch_normalized_league_truth(league_key, team_keys, target_week)
    schedule = client.fetch_team_matchups(league_key, team_keys, weeks)
    readiness_snapshot = truth.as_readiness_snapshot(schedule)
    print(json.dumps({
        "league_key": truth.league_key,
        "target_week": truth.week,
        "settings_verified": truth.settings_verified,
        "scoring_type": truth.scoring_type,
        "num_teams": truth.num_teams,
        "roster_position_count": len(truth.roster_positions),
        "teams": len(truth.team_keys),
        "roster_teams": len(readiness_snapshot.roster_team_keys),
        "roster_players": sum(len(roster.players) for roster in truth.rosters),
        "standings_teams": len(readiness_snapshot.standings_team_keys),
        "schedule_complete": schedule.complete,
        "schedule_matchups": len(schedule.matchups),
        "retrieved_at": truth.retrieved_at.isoformat(),
        "resource_hashes": dict(truth.payload_hashes),
        "raw_provider_payloads_logged": False,
        "provider_write_actions": 0,
    }, sort_keys=True))
    return 0 if (
        truth.settings_verified
        and set(truth.team_keys) == set(team_keys)
        and set(readiness_snapshot.roster_team_keys) == set(team_keys)
        and set(readiness_snapshot.standings_team_keys) == set(team_keys)
        and schedule.complete
    ) else 1


if __name__ == "__main__":
    raise SystemExit(main())
