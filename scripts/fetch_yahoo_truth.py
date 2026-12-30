"""Read-only Yahoo league truth resource smoke check.

Prints only resource identities, retrieval timestamps, and SHA-256 hashes.
Raw roster/player XML is never emitted to CI logs.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dna.yahoo_api import YahooFantasyReadOnlyClient


def main() -> int:
    token = os.environ.get("YAHOO_ACCESS_TOKEN", "")
    league_key = os.environ.get("YAHOO_LEAGUE_KEY", "")
    team_ids = [
        value.strip() for value in
        os.environ.get("YAHOO_TEAM_IDS", "").split(",") if value.strip()
    ]
    week = int(os.environ.get("YAHOO_SHADOW_WEEK", "16"))
    if not token or not league_key or not team_ids:
        print(
            "Required runtime environment: YAHOO_ACCESS_TOKEN, "
            "YAHOO_LEAGUE_KEY, YAHOO_TEAM_IDS.",
            file=sys.stderr,
        )
        return 2
    team_keys = [f"{league_key}.t.{team_id}" for team_id in team_ids]
    snapshots = YahooFantasyReadOnlyClient(token).fetch_league_truth_resources(
        league_key, team_keys, week
    )
    print(json.dumps({
        "league_key": league_key,
        "week": week,
        "resource_count": len(snapshots),
        "resources": [
            {
                "resource": item.resource_name,
                "team_key": item.team_key,
                "retrieved_at": item.retrieved_at.isoformat(),
                "payload_sha256": item.payload_sha256,
            }
            for item in snapshots
        ],
        "raw_payload_logged": False,
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
