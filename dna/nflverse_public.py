"""Public nflverse injury-report CSV adapter.

nflverse aggregates injury-report fields but the current release does not
provide a per-row report timestamp. Rows are timestamped at retrieval as
snapshot observations, never presented as exact injury-event times.
"""
from __future__ import annotations

import csv
import io
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from urllib.request import Request, urlopen

from .data_ingestion import NFLDataAdapter, RawNFLUpdate
from .models import EventKind, EvidenceStatus

Transport = Callable[[str, float], bytes]


def _https_get_csv(url: str, timeout: float) -> bytes:
    request = Request(url, headers={
        "Accept": "text/csv",
        "User-Agent": "DNA-Fantasy-Intelligence/0.1",
    })
    with urlopen(request, timeout=timeout) as response:
        if response.status != 200:
            raise ValueError(f"nflverse returned HTTP {response.status}")
        return response.read()


@dataclass(frozen=True)
class NflverseInjuryFeedConfig:
    season: int
    timeout_seconds: float = 20.0

    def __post_init__(self):
        if self.season < 1999 or self.season > 2100:
            raise ValueError("season is outside supported range")
        if self.timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")

    @property
    def url(self) -> str:
        return (
            "https://github.com/nflverse/nflverse-data/releases/download/injuries/"
            f"injuries_{self.season}.csv"
        )


@dataclass(frozen=True)
class NflverseInjurySnapshot:
    season: int
    updates: tuple[RawNFLUpdate, ...]
    season_rows: int
    retrieved_at: datetime
    rejected_rows: tuple[str, ...]

    @property
    def complete(self) -> bool:
        return bool(self.updates) and not self.rejected_rows


class NflverseInjuryReportAdapter(NFLDataAdapter):
    """Fetch and normalize one season of public nflverse injury-report rows."""

    source_name = "nflverse-injury-reports"

    def __init__(
        self,
        config: NflverseInjuryFeedConfig,
        *,
        transport: Transport = _https_get_csv,
        clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    ):
        self.config, self.transport, self.clock = config, transport, clock

    def fetch_snapshot(self) -> NflverseInjurySnapshot:
        payload = self.transport(self.config.url, self.config.timeout_seconds)
        try:
            reader = csv.DictReader(io.StringIO(payload.decode("utf-8-sig")))
        except UnicodeDecodeError as exc:
            raise ValueError("nflverse injury CSV is not UTF-8") from exc
        required = {
            "season", "week", "team", "gsis_id", "full_name", "position",
            "report_primary_injury", "report_status", "practice_status",
        }
        if not reader.fieldnames or not required.issubset(set(reader.fieldnames)):
            missing = sorted(required.difference(reader.fieldnames or ()))
            raise ValueError(
                f"nflverse injury CSV schema missing columns {missing}; "
                f"actual headers={reader.fieldnames}"
            )
        retrieved = self.clock()
        if retrieved.tzinfo is None or retrieved.utcoffset() is None:
            raise ValueError("adapter clock must return a timezone-aware datetime")
        retrieved = retrieved.astimezone(timezone.utc)
        updates: list[RawNFLUpdate] = []
        rejected: list[str] = []
        season_rows = 0
        for index, row in enumerate(reader):
            try:
                if int(row["season"]) != self.config.season:
                    continue
                season_rows += 1
                player = str(row.get("full_name") or "").strip()
                team = str(row.get("team") or "").strip()
                player_id = str(row.get("gsis_id") or "").strip()
                if not player or not team or not player_id:
                    rejected.append(f"row[{index}]: missing player/team/GSIS identity")
                    continue
                status = str(row.get("report_status") or "").strip() or "not specified"
                practice = str(row.get("practice_status") or "").strip() or "not specified"
                injury = str(row.get("report_primary_injury") or "").strip() or "not specified"
                week = str(row.get("week") or "").strip()
                statement = (
                    f"{player} ({str(row.get('position') or '').strip()}) {team}: injury={injury}; "
                    f"report_status={status}; practice_status={practice}; week={week}. "
                    f"nflverse provides no per-row report timestamp; snapshot observed at {retrieved.isoformat()}."
                )
                record_id = "|".join((
                    str(self.config.season), week, player_id, injury, status, practice,
                ))
                updates.append(RawNFLUpdate(
                    source=self.source_name,
                    source_record_id=record_id,
                    kind=EventKind.INJURY,
                    player_name=player,
                    team=team,
                    occurred_at=retrieved,
                    retrieved_at=retrieved,
                    status=EvidenceStatus.INFERRED,
                    statement=statement,
                    source_url=self.config.url,
                ))
            except (TypeError, ValueError) as exc:
                rejected.append(f"row[{index}]: {type(exc).__name__}")
        return NflverseInjurySnapshot(
            season=self.config.season,
            updates=tuple(updates),
            season_rows=season_rows,
            retrieved_at=retrieved,
            rejected_rows=tuple(rejected),
        )

    def fetch_updates(self, *, since: datetime | None = None) -> tuple[RawNFLUpdate, ...]:
        if since is not None:
            if since.tzinfo is None or since.utcoffset() is None:
                raise ValueError("since must be timezone-aware")
            raise ValueError(
                "since filtering is unavailable: current nflverse injury rows have no per-row source timestamp"
            )
        return self.fetch_snapshot().updates
