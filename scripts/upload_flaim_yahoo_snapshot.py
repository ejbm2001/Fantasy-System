"""Upload a normalized Flaim Yahoo snapshot to a local D.N.A. API."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

import httpx


ALLOWED_LEAGUES = {"131831", "1308208"}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--league-id", required=True, choices=sorted(ALLOWED_LEAGUES))
    parser.add_argument("--snapshot", required=True, type=Path, help="JSON file containing the normalized snapshot")
    parser.add_argument(
        "--api-base-url",
        default=os.getenv("DNA_API_BASE_URL", "http://127.0.0.1:8000"),
    )
    args = parser.parse_args()

    bearer_token = os.getenv("DNA_BEARER_TOKEN")
    if not bearer_token:
        parser.error("DNA_BEARER_TOKEN must be set in the environment; never pass tokens on the command line")

    snapshot = json.loads(args.snapshot.read_text(encoding="utf-8"))
    if not isinstance(snapshot, dict) or str(snapshot.get("league_id")) != args.league_id:
        parser.error("snapshot league_id does not match --league-id")

    url = (
        args.api_base_url.rstrip("/")
        + f"/v1/yahoo/leagues/{args.league_id}/flaim-snapshots"
    )
    response = httpx.post(
        url,
        json={"snapshot": snapshot},
        headers={"Authorization": f"Bearer {bearer_token}"},
        timeout=20.0,
        follow_redirects=False,
    )
    response.raise_for_status()
    print(json.dumps(response.json(), indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
