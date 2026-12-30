"""Normalize a private JSON export of the five read-only Flaim Yahoo calls."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from dna.yahoo_live_snapshot_bridge import build_flaim_yahoo_live_snapshot


REQUIRED_FIELDS = (
    "league_id",
    "season",
    "retrieved_at",
    "league_info",
    "own_roster",
    "all_teams",
    "available_players",
    "standings",
)


def normalize_export(export: dict[str, Any]) -> dict[str, Any]:
    missing = [field for field in REQUIRED_FIELDS if field not in export]
    if missing:
        raise ValueError(f"Flaim export is missing required fields: {', '.join(missing)}")
    return build_flaim_yahoo_live_snapshot(
        league_id=str(export["league_id"]),
        season=export["season"],
        retrieved_at=export["retrieved_at"],
        league_info=export["league_info"],
        own_roster=export["own_roster"],
        all_teams=export["all_teams"],
        available_players=export["available_players"],
        standings=export["standings"],
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path, help="Private JSON export of the five Flaim reads")
    parser.add_argument("--output", required=True, type=Path, help="Destination for the normalized snapshot JSON")
    args = parser.parse_args()

    try:
        export = json.loads(args.input.read_text(encoding="utf-8"))
        if not isinstance(export, dict):
            raise ValueError("Flaim export must be a JSON object")
        normalized = normalize_export(export)
        args.output.write_text(
            json.dumps(normalized, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        parser.error(str(exc))

    print(f"Normalized {normalized['league_name']} snapshot to {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
