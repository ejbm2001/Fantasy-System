"""Public nflverse injury-report CSV adapter (CC BY 4.0; attribution required).

This source aggregates NFL/team injury-report data. Claims remain INFERRED,
not VERIFIED, until independently corroborated against an official report.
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
    request = Request(url, headers={"Accept": "text/csv", "User-Agent": "DNA-Fantasy-Intelligence/0.1"})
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


class NflverseInjuryReportAdapter(NFLDataAdapter):
    """Fetch and normalize one season of public nflverse injury-report rows."""

    source_name = "nflverse-injury-reports"

    def __init__(self, config: NflverseInjuryFeedConfig, *, transport: Transport = _https_get_csv,
                 clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc)):
        self.config, self.transport, self.clock = config, transport, clock

    def fetch_updates(self, *, since: datetime | None = None) -> tuple[RawNFLUpdate, ...]:
        if since is not None and (since.tzinfo is None or since.utcoffset() is None):
            raise ValueError("since must be timezone-aware")
        payload = self.transport(self.config.url, self.config.timeout_seconds)
        try:
            reader = csv.DictReader(io.StringIO(payload.decode("utf-8-sig")))
        except UnicodeDecodeError as exc:
            raise ValueError("nflverse injury CSV is not UTF-8") from exc
        required = {"season", "week", "team", "gsis_id", "full_name", "position",
                    "report_primary_injury", "report_status", "practice_status", "date_modified"}
        if not reader.fieldnames or not required.issubset(set(reader.fieldnames)):
            missing = sorted(required.difference(reader.fieldnames or ()))\n            raise ValueError(f"nflverse injury CSV schema missing columns {missing}; actual headers={reader.fieldnames}")
        retrieved = self.clock()
        if retrieved.tzinfo is None or retrieved.utcoffset() is None:
            raise ValueError("adapter clock must return a timezone-aware datetime")
        updates = []
        for index, row in enumerate(reader):
            try:
                if int(row["season"]) != self.config.season:
                    continue
                player, team, player_id = row["full_name"].strip(), row["team"].strip(), row["gsis_id"].strip()
                if not player or not team or not player_id:
                    continue
                occurred = datetime.fromisoformat(row["date_modified"].replace("Z", "+00:00"))
                if occurred.tzinfo is None or occurred.utcoffset() is None:
                    raise ValueError("date_modified must include timezone")
                if since is not None and occurred < since:
                    continue
                status = row["report_status"].strip() or "not specified"
                practice = row["practice_status"].strip() or "not specified"
                injury = row["report_primary_injury"].strip() or "not specified"
                statement = f"{player} ({row['position'].strip()}) {team}: injury={injury}; report_status={status}; practice_status={practice}; week={row['week']}."
                updates.append(RawNFLUpdate(
                    source=self.source_name,
                    source_record_id=f"{self.config.season}:{row['week']}:{player_id}:{occurred.isoformat()}",
                    kind=EventKind.INJURY, player_name=player, team=team,
                    occurred_at=occurred, retrieved_at=retrieved,
                    status=EvidenceStatus.INFERRED, statement=statement,
                    source_url=self.config.url,
                ))
            except (TypeError, ValueError) as exc:
                raise ValueError(f"invalid nflverse injury row {index}: {exc}") from exc
        return tuple(updates)
