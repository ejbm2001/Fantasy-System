"""Read-only nflverse weekly snap-count feed adapter.

Snap counts are usage evidence, not future-role predictions. The source data
has season/week identifiers but no per-row event timestamp, so this adapter
preserves week granularity and only timestamps retrieval; it never invents a
game kickoff time.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
import csv
import io
import math
from hashlib import sha256
from urllib.request import Request, urlopen

from .models import EvidenceRecord, EvidenceStatus

SNAP_COUNTS_URL = (
    "https://github.com/nflverse/nflverse-data/releases/download/"
    "snap_counts/snap_counts_{season}.csv"
)
SOURCE_NAME = "nflverse-pfr-snap-counts"
REQUIRED_COLUMNS = {
    "game_id", "season", "game_type", "week", "player", "pfr_player_id",
    "position", "team", "opponent", "offense_snaps", "offense_pct",
    "defense_snaps", "defense_pct", "st_snaps", "st_pct",
}


class SnapCountsFeedError(RuntimeError):
    """Raised when snap-count data cannot be normalized safely."""


def _https_get(url: str, timeout: float) -> str:
    request = Request(url, headers={
        "Accept": "text/csv",
        "User-Agent": "DNA-Fantasy-Intelligence/0.1",
    })
    with urlopen(request, timeout=timeout) as response:
        if response.status != 200:
            raise SnapCountsFeedError(f"nflverse returned HTTP {response.status}")
        return response.read().decode("utf-8")


@dataclass(frozen=True)
class SnapCountRecord:
    game_id: str
    season: int
    game_type: str
    week: int
    player_name: str
    pfr_player_id: str
    position: str
    team: str
    opponent: str
    offense_snaps: float
    offense_pct: float
    defense_snaps: float
    defense_pct: float
    special_teams_snaps: float
    special_teams_pct: float
    retrieved_at: datetime
    evidence: EvidenceRecord
    identity_verified: bool = True


@dataclass(frozen=True)
class SnapCountsResult:
    season: int
    records: tuple[SnapCountRecord, ...]
    retrieved_at: datetime
    rejected_rows: tuple[str, ...]

    @property
    def complete(self) -> bool:
        return bool(self.records) and not self.rejected_rows

    @property
    def unresolved_identity_count(self) -> int:
        return sum(not item.identity_verified for item in self.records)


class NflverseSnapCountsAdapter:
    def __init__(
        self,
        season: int,
        *,
        transport: Callable[[str, float], str] = _https_get,
        clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
        timeout_seconds: float = 30.0,
    ) -> None:
        if not 2012 <= season <= 2100:
            raise ValueError("season must be 2012 or later")
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        self.season = season
        self.transport = transport
        self.clock = clock
        self.timeout_seconds = timeout_seconds

    @property
    def source_name(self) -> str:
        return SOURCE_NAME

    def fetch_records(self) -> SnapCountsResult:
        url = SNAP_COUNTS_URL.format(season=self.season)
        try:
            payload = self.transport(url, self.timeout_seconds)
        except Exception as exc:
            raise SnapCountsFeedError("nflverse snap-count download failed") from exc
        try:
            reader = csv.DictReader(io.StringIO(payload))
            headers = set(reader.fieldnames or ())
            missing = REQUIRED_COLUMNS - headers
            if missing:
                raise SnapCountsFeedError(
                    "snap-count schema missing columns: " + ", ".join(sorted(missing))
                )
            rows = list(reader)
        except csv.Error as exc:
            raise SnapCountsFeedError("nflverse snap-count CSV is malformed") from exc
        retrieved_at = self.clock()
        if retrieved_at.tzinfo is None or retrieved_at.utcoffset() is None:
            raise ValueError("adapter clock must be timezone-aware")
        retrieved_at = retrieved_at.astimezone(timezone.utc)
        output: list[SnapCountRecord] = []
        rejected: list[str] = []
        seen: set[tuple[str, str]] = set()
        for index, row in enumerate(rows, start=2):
            try:
                row_season = self._integer(row["season"], "season", 2012, 2100)
                if row_season != self.season:
                    raise ValueError("row season does not match requested season")
                week = self._integer(row["week"], "week", 1, 30)
                game_type = self._text(row["game_type"], "game_type").upper()
                if game_type not in {"REG", "POST", "PRE"}:
                    raise ValueError("unsupported game_type")
                game_id = self._text(row["game_id"], "game_id")
                raw_position = row.get("position")
                position = raw_position.strip().upper() if isinstance(raw_position, str) and raw_position.strip() else "UNKNOWN"
                raw_player_id_value = row.get("pfr_player_id")
                raw_player_id = raw_player_id_value.strip() if isinstance(raw_player_id_value, str) else ""
                player = self._text(row["player"], "player")
                team = self._text(row["team"], "team").upper()
                identity_verified = bool(raw_player_id)
                player_id = raw_player_id or (
                    "unresolved:" + sha256(
                        "\\x1f".join((game_id, player, team, position)).encode("utf-8")
                    ).hexdigest()[:20]
                )
                identity = (game_id, player_id)
                if identity in seen:
                    raise ValueError("duplicate game/player record")
                opponent = self._text(row["opponent"], "opponent").upper()
                offense_snaps = self._number(row["offense_snaps"], "offense_snaps", 0)
                defense_snaps = self._number(row["defense_snaps"], "defense_snaps", 0)
                st_snaps = self._number(row["st_snaps"], "st_snaps", 0)
                offense_pct = self._number(row["offense_pct"], "offense_pct", 0, 1)
                defense_pct = self._number(row["defense_pct"], "defense_pct", 0, 1)
                st_pct = self._number(row["st_pct"], "st_pct", 0, 1)
                evidence = EvidenceRecord(
                    evidence_id=f"nflverse-snap-{game_id}-{player_id}",
                    status=EvidenceStatus.INFERRED,
                    source=SOURCE_NAME,
                    retrieved_at=retrieved_at,
                    statement=(
                        f"nflverse/PFR snap participation for {player} ({team}) "
                        f"in season {self.season} week {week}; week-level source precision. "
                        + ("PFR identity verified." if identity_verified else
                           "PFR ID missing; fallback identity is quarantined from player joins.")
                    ),
                    source_url=url,
                )
                output.append(SnapCountRecord(
                    game_id=game_id, season=row_season, game_type=game_type,
                    week=week, player_name=player, pfr_player_id=player_id,
                    position=position, team=team, opponent=opponent,
                    offense_snaps=offense_snaps, offense_pct=offense_pct,
                    defense_snaps=defense_snaps, defense_pct=defense_pct,
                    special_teams_snaps=st_snaps, special_teams_pct=st_pct,
                    retrieved_at=retrieved_at, evidence=evidence,
                    identity_verified=identity_verified,
                ))
                seen.add(identity)
            except (KeyError, TypeError, ValueError) as exc:
                rejected.append(f"row[{index}]: {exc}")
        if not output:
            raise SnapCountsFeedError("nflverse snap-count feed contains no usable records")
        return SnapCountsResult(
            season=self.season, records=tuple(output),
            retrieved_at=retrieved_at, rejected_rows=tuple(rejected),
        )

    @staticmethod
    def _text(value: object, field: str) -> str:
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{field} is required")
        return value.strip()

    @staticmethod
    def _integer(value: object, field: str, minimum: int, maximum: int) -> int:
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{field} is required")
        try:
            result = int(value)
        except ValueError as exc:
            raise ValueError(f"{field} must be an integer") from exc
        if not minimum <= result <= maximum:
            raise ValueError(f"{field} is outside valid range")
        return result

    @staticmethod
    def _number(value: object, field: str, minimum: float,
                maximum: float | None = None) -> float:
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{field} is required")
        try:
            result = float(value)
        except ValueError as exc:
            raise ValueError(f"{field} must be numeric") from exc
        if not math.isfinite(result) or result < minimum:
            raise ValueError(f"{field} is outside valid range")
        if maximum is not None and result > maximum:
            raise ValueError(f"{field} is outside valid range")
        return result
