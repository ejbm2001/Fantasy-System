"""Opt-in, read-only smoke test for D.N.A.'s live nflverse results preview.

This script targets a staging API only. It performs one authenticated GET and
fails closed unless the response explicitly confirms preview-only behavior,
zero writes, and no scoring. It never prints or persists the bearer token.
"""

from __future__ import annotations

import json
import os
import sys
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


def required_env(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise SystemExit(f"Missing required environment variable: {name}")
    return value


class NoRedirectHandler(HTTPRedirectHandler):
    def redirect_request(self, request, response, code, message, headers, new_url):
        return None


def main() -> int:
    base_url = required_env("DNA_LIVE_TEST_BASE_URL").rstrip("/")
    token = required_env("DNA_LIVE_TEST_JWT")
    season = int(required_env("DNA_LIVE_TEST_SEASON"))
    week = int(required_env("DNA_LIVE_TEST_WEEK"))
    season_type = os.environ.get("DNA_LIVE_TEST_SEASON_TYPE", "REG").strip().upper()

    parsed = urlsplit(base_url)
    hostname = (parsed.hostname or "").lower()
    local_host = hostname in {"localhost", "127.0.0.1"}
    if parsed.scheme != "https" and not local_host:
        raise SystemExit("Refusing non-HTTPS API URL; use an HTTPS staging endpoint.")
    if not local_host and "staging" not in hostname:
        raise SystemExit("Refusing non-staging host; this smoke test is staging-only.")
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise SystemExit("Base URL must not contain credentials, query parameters, or fragments.")
    if parsed.path not in {"", "/"}:
        raise SystemExit("Base URL must be the staging origin without an API path prefix.")
    if not 1999 <= season <= 2100 or not 1 <= week <= 22:
        raise SystemExit("Season or week is outside the supported NFL range.")
    if season_type not in {"REG", "POST"}:
        raise SystemExit("Season type must be REG or POST.")

    query = urlencode({"season": season, "week": week, "season_type": season_type})
    url = f"{base_url}/v1/results/weekly/preview?{query}"
    request = Request(
        url,
        headers={
            "Accept": "application/json",
            "Authorization": f"Bearer {token}",
            "User-Agent": "DNA-Staging-ReadOnly-Smoke/1.0",
        },
        method="GET",
    )
    try:
        opener = build_opener(NoRedirectHandler())
        with opener.open(request, timeout=40) as response:
            if response.status != 200:
                raise SystemExit(f"Live preview returned HTTP {response.status}.")
            payload = json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        raise SystemExit(f"Live preview returned HTTP {exc.code}; response body withheld.") from None
    except (URLError, TimeoutError, OSError) as exc:
        raise SystemExit(f"Live preview request failed: {type(exc).__name__}.") from None
    except (UnicodeError, json.JSONDecodeError):
        raise SystemExit("Live preview returned an invalid JSON response.") from None

    if not isinstance(payload, dict):
        raise SystemExit("Live preview response must be a JSON object.")
    required = {
        "status": "preview_only",
        "source": "nflverse:stats_player_week",
        "season": season,
        "week": week,
        "season_type": season_type,
        "scoring_performed": False,
        "final_confirmation_required_to_score": True,
        "writes_performed": 0,
    }
    mismatches = [key for key, expected in required.items() if payload.get(key) != expected]
    if mismatches:
        raise SystemExit(
            "Live preview did not satisfy its read-only contract; mismatched fields: "
            + ", ".join(mismatches)
        )
    if not isinstance(payload.get("owner_id"), str) or not payload["owner_id"]:
        raise SystemExit("Live preview did not return an authenticated owner scope.")
    if not isinstance(payload.get("retrieved_at"), str) or not payload["retrieved_at"]:
        raise SystemExit("Live preview did not return a retrieval timestamp.")
    row_count = payload.get("feed_row_count")
    if isinstance(row_count, bool) or not isinstance(row_count, int) or row_count < 0:
        raise SystemExit("Live preview returned an invalid feed row count.")
    if not isinstance(payload.get("reconciliation"), dict):
        raise SystemExit("Live preview did not return a reconciliation report.")

    reconciliation = payload["reconciliation"]
    counts = reconciliation.get("counts", {})
    if not isinstance(counts, dict):
        counts = {}
    print(
        json.dumps(
            {
                "status": "passed_read_only_live_feed_smoke",
                "season": season,
                "week": week,
                "season_type": season_type,
                "source": payload["source"],
                "retrieved_at": payload["retrieved_at"],
                "feed_row_count": row_count,
                "reconciliation_counts": counts,
                "scoring_performed": False,
                "writes_performed": 0,
            },
            indent=2,
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
