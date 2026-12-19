"""Read-only nflverse weekly player statistics and opportunity feed.

The source is week-granular and has no per-row publication timestamp. It
supplies box-score usage (carries/targets) plus target-share/air-yards-share
features. Missing values remain None; they are never silently converted to
zero. Player IDs are GSIS identifiers when supplied.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256
import csv
import io
import math
from urllib.request import Request, urlopen

from .models import EvidenceRecord, EvidenceStatus

PLAYER_STATS_URL = (
    "https://github.com/nflverse/nflverse-data/releases/download/"
    "stats_player/stats_player_week_{season}.csv"
)
SOURCE_NAME = "nflverse-weekly-player-stats"
REQUIRED_COLUMNS = {
    "season", "week", "season_type", "position", "carries", "targets",
    "receptions", "rushing_yards", "receiving_yards", "target_share",
    "air_yards_share", "wopr",
}


class PlayerStatsFeedError(RuntimeError):
    """Raised when weekly player stats cannot be normalized safely."""


def _https_get(url: str, timeout: float) -> str:
    request = Request(url, headers={
        "Accept": "text/csv",
        "User-Agent": "DNA-Fantasy-Intelligence/0.1",
    })
    with urlopen(request, timeout=timeout) as response:
        if response.status != 200:
            raise PlayerStatsFeedError(f"nflverse returned HTTP {response.status}")
        return response.read().decode("utf-8")


@dataclass(frozen=True)
class PlayerUsageRecord:
    player_id: str
    identity_verified: bool
    player_name: str
    position: str
    team: str
    opponent: str | None
    season: int
    week: int
    season_type: str
    carries: float | None
    targets: float | None
    receptions: float | None
    rushing_yards: float | None
    receiving_yards: float | None
    rushing_tds: float | None
    receiving_tds: float | None
    target_share: float | None
    air_yards_share: float | None
    wopr: float | None
    retrieved_at: datetime
    evidence: EvidenceRecord


@dataclass(frozen=True)
class PlayerStatsResult:
    season: int
    records: tuple[PlayerUsageRecord, ...]
    retrieved_at: datetime
    rejected_rows: tuple[str, ...]

    @property
    def complete(self) -> bool:
        return bool(self.records) and not self.rejected_rows

    @property
    def unresolved_identity_count(self) -> int:
        return sum(not item.identity_verified for item in self.records)


class NflversePlayerStatsAdapter:
    def __init__(
        self,
        season: int,
        *,
        transport: Callable[[str, float], str] = _https_get,
        clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
        timeout_seconds: float = 45.0,
    ) -> None:
        if not 1999 <= season <= 2100:
            raise ValueError("season must be 1999 or later")
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        self.season = season
        self.transport = transport
        self.clock = clock
        self.timeout_seconds = timeout_seconds

    def fetch_records(self) -> PlayerStatsResult:
        url = PLAYER_STATS_URL.format(season=self.season)
        try:
            payload = self.transport(url, self.timeout_seconds)
            reader = csv.DictReader(io.StringIO(payload))
            headers = set(reader.fieldnames or ())
            missing = REQUIRED_COLUMNS - headers
            if missing:
                raise PlayerStatsFeedError(
                    "player stats schema missing columns: " + ", ".join(sorted(missing))
                )
            if not ({"player_id", "gsis_id"} & headers):
                raise PlayerStatsFeedError("player stats schema missing GSIS player identity")
            if not ({"player_name", "player_display_name", "full_name"} & headers):
                raise PlayerStatsFeedError("player stats schema missing player name")
            if not ({"team", "recent_team"} & headers):
                raise PlayerStatsFeedError("player stats schema missing team")
            rows = list(reader)
        except PlayerStatsFeedError:
            raise
        except Exception as exc:
            raise PlayerStatsFeedError("nflverse player stats download or CSV parse failed") from exc

        retrieved_at = self.clock()
        if retrieved_at.tzinfo is None or retrieved_at.utcoffset() is None:
            raise ValueError("player stats clock must be timezone-aware")
        retrieved_at = retrieved_at.astimezone(timezone.utc)
        output: list[PlayerUsageRecord] = []
        rejected: list[str] = []
        seen: set[tuple[str, int, int, str, str]] = set()
        for index, row in enumerate(rows, start=2):
            try:
                season = self._integer(row.get("season"), "season", 1999, 2100)
                if season != self.season:
                    raise ValueError("row season does not match requested season")
                week = self._integer(row.get("week"), "week", 1, 30)
                season_type = self._text(row.get("season_type"), "season_type").upper()
                if season_type not in {"REG", "POST", "PRE"}:
                    raise ValueError("unsupported season_type")
                player_name = self._first_text(
                    row, ("player_name", "player_display_name", "full_name"), "player_name"
                )
                position = self._text(row.get("position"), "position").upper()
                team = self._first_text(row, ("team", "recent_team"), "team").upper()
                opponent = self._optional_text(row.get("opponent_team"))
                raw_id = self._first_text_optional(row, ("player_id", "gsis_id"))
                identity_verified = bool(raw_id)
                player_id = raw_id or (
                    "unresolved:" + sha256(
                        "\x1f".join((str(season), str(week), season_type, player_name, team, position)).encode("utf-8")
                    ).hexdigest()[:20]
                )
                identity = (player_id, season, week, season_type, team)
                if identity in seen:
                    raise ValueError("duplicate player/week record")
                values = {
                    field: self._optional_number(row.get(field), field, minimum=0)
                    for field in (
                        "carries", "targets", "receptions", "rushing_yards",
                        "receiving_yards", "rushing_tds", "receiving_tds",
                    )
                }
                target_share = self._optional_number(row.get("target_share"), "target_share", 0, 1)
                air_yards_share = self._optional_number(row.get("air_yards_share"), "air_yards_share", 0, 1)
                wopr = self._optional_number(row.get("wopr"), "wopr")
                evidence = EvidenceRecord(
                    evidence_id=f"nflverse-player-stats-{player_id}-{season}-{week}-{season_type}",
                    status=EvidenceStatus.INFERRED,
                    source=SOURCE_NAME,
                    retrieved_at=retrieved_at,
                    statement=(
                        f"Weekly NFL box-score/opportunity stats for {player_name} ({team}), "
                        f"season {season} week {week}; week-level source precision. "
                        + ("GSIS identity verified." if identity_verified else
                           "GSIS identity absent; fallback identity is quarantined from player joins.")
                    ),
                    source_url=url,
                )
                output.append(PlayerUsageRecord(
                    player_id=player_id, identity_verified=identity_verified,
                    player_name=player_name, position=position, team=team,
                    opponent=opponent, season=season, week=week,
                    season_type=season_type, **values,
                    target_share=target_share, air_yards_share=air_yards_share,
                    wopr=wopr, retrieved_at=retrieved_at, evidence=evidence,
                ))
                seen.add(identity)
            except (KeyError, TypeError, ValueError) as exc:
                rejected.append(f"row[{index}]: {exc}")
        if not output:
            raise PlayerStatsFeedError("player stats feed contains no usable records")
        return PlayerStatsResult(
            season=self.season, records=tuple(output), retrieved_at=retrieved_at,
            rejected_rows=tuple(rejected),
        )

    @staticmethod
    def _text(value: object, field: str) -> str:
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{field} is required")
        return value.strip()

    @classmethod
    def _first_text(cls, row: dict, fields: tuple[str, ...], label: str) -> str:
        value = cls._first_text_optional(row, fields)
        if not value:
            raise ValueError(f"{label} is required")
        return value

    @staticmethod
    def _first_text_optional(row: dict, fields: tuple[str, ...]) -> str:
        for field in fields:
            value = row.get(field)
            if isinstance(value, str) and value.strip() and value.strip().casefold() not in {"na", "n/a", "nan", "none", "null"}:
                return value.strip()
        return ""

    @staticmethod
    def _optional_text(value: object) -> str | None:
        return value.strip() if isinstance(value, str) and value.strip() else None

    @staticmethod
    def _integer(value: object, field: str, minimum: int, maximum: int) -> int:
        try:
            result = int(str(value).strip())
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{field} must be an integer") from exc
        if not minimum <= result <= maximum:
            raise ValueError(f"{field} is outside valid range")
        return result

    @staticmethod
    def _optional_number(
        value: object, field: str, minimum: float | None = None,
        maximum: float | None = None,
    ) -> float | None:
        if value is None or (isinstance(value, str) and value.strip().casefold() in {"", "na", "n/a", "nan", "none", "null"}):
            return None
        if isinstance(value, bool):
            raise ValueError(f"{field} must be numeric")
        try:
            result = float(value)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{field} must be numeric") from exc
        if not math.isfinite(result):
            raise ValueError(f"{field} must be finite")
        if minimum is not None and result < minimum:
            raise ValueError(f"{field} is below valid range")
        if maximum is not None and result > maximum:
            raise ValueError(f"{field} is above valid range")
        return result
