"""Read-only weekly player-results adapter for nflverse CSV releases.

nflverse publishes week-level player stats as versioned season release assets.
This adapter records retrieval/source provenance and deliberately does not infer
missing player IDs or fantasy points.
"""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Protocol

import httpx

NFLVERSE_PLAYER_STATS_URL = (
    "https://github.com/nflverse/nflverse-data/releases/download/"
    "stats_player/stats_player_week_{season}.csv"
)
REQUIRED_COLUMNS = {
    "player_id",
    "season",
    "week",
    "season_type",
    "fantasy_points_ppr",
}


class HttpGetter(Protocol):
    def get(self, url: str, *, timeout: float) -> httpx.Response: ...


@dataclass(frozen=True)
class WeeklyPlayerResult:
    player_id: str
    season: int
    week: int
    fantasy_points_ppr: float
    source: str
    source_record_id: str
    retrieved_at: datetime
    season_type: str = "REG"


class ResultsFeedError(RuntimeError):
    """Raised when an external result feed is unavailable or structurally invalid."""


def fetch_weekly_player_results(
    season: int,
    week: int,
    *,
    season_type: str = "REG",
    retrieved_at: datetime | None = None,
    client: HttpGetter | None = None,
) -> list[WeeklyPlayerResult]:
    """Fetch a season CSV and return only rows for the requested regular-season week."""
    season_type = season_type.upper()
    if season_type not in {"REG", "POST"}:
        raise ValueError("season_type must be REG or POST")
    if season < 1999 or not 1 <= week <= 22:
        raise ValueError("season or week is outside supported NFL bounds")
    timestamp = retrieved_at or datetime.now(UTC)
    if timestamp.tzinfo is None or timestamp.utcoffset() is None:
        raise ValueError("retrieved_at must include a timezone")
    url = NFLVERSE_PLAYER_STATS_URL.format(season=season)
    owns_client = client is None
    http = client or httpx.Client(follow_redirects=True)
    try:
        response = http.get(url, timeout=30.0)
        response.raise_for_status()
    except httpx.HTTPError as exc:
        raise ResultsFeedError("nflverse player results request failed") from exc
    finally:
        if owns_client:
            http.close()

    try:
        reader = csv.DictReader(io.StringIO(response.text))
        columns = set(reader.fieldnames or [])
        missing = REQUIRED_COLUMNS - columns
        if missing:
            raise ResultsFeedError(
                "nflverse player results schema missing required columns: "
                + ", ".join(sorted(missing))
            )
        results = []
        seen_player_ids: set[str] = set()
        for row in reader:
            try:
                row_season = int(row["season"])
                row_week = int(row["week"])
            except (TypeError, ValueError) as exc:
                raise ResultsFeedError("nflverse row has invalid season/week") from exc
            row_type = (row.get("season_type") or "").upper()
            if row_season != season or row_week != week or row_type != season_type:
                continue
            player_id = (row.get("player_id") or "").strip()
            points_raw = (row.get("fantasy_points_ppr") or "").strip()
            if not player_id or not points_raw:
                raise ResultsFeedError(
                    "nflverse target-week row is missing player ID or fantasy points"
                )
            if player_id in seen_player_ids:
                raise ResultsFeedError(
                    "nflverse target week contains duplicate player IDs"
                )
            seen_player_ids.add(player_id)
            try:
                points = float(points_raw)
            except ValueError as exc:
                raise ResultsFeedError("nflverse row has invalid fantasy points") from exc
            if points != points or points in (float("inf"), float("-inf")):
                raise ResultsFeedError("nflverse row has non-finite fantasy points")
            results.append(
                WeeklyPlayerResult(
                    player_id=player_id,
                    season=season,
                    week=week,
                    fantasy_points_ppr=points,
                    source="nflverse:stats_player_week",
                    source_record_id=f"nflverse:{season}:{season_type}:{week}:{player_id}",
                    retrieved_at=timestamp,
                    season_type=season_type,
                )
            )
        return results
    except (csv.Error, UnicodeError) as exc:
        raise ResultsFeedError("nflverse player results CSV could not be parsed") from exc
