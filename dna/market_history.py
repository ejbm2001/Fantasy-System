"""Durable, idempotent history of observed sportsbook market snapshots.

The first stored observation is not claimed to be the bookmaker's true opening
line. Movement is computed only between timestamped observations captured by
D.N.A.; handle and ticket percentages remain separate nullable fields.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import sqlite3
from typing import Iterable

from .market_feed import NFLMarketLine


@dataclass(frozen=True)
class ObservedLineMovement:
    event_id: str
    provider: str
    first_observed_at: datetime
    latest_observed_at: datetime
    first_observed_spread: float
    latest_observed_spread: float
    spread_change: float
    first_observed_total: float
    latest_observed_total: float
    total_change: float
    first_handle_pct: float | None
    latest_handle_pct: float | None
    first_ticket_pct: float | None
    latest_ticket_pct: float | None
    sample_count: int


class SQLiteMarketLineHistoryStore:
    def __init__(self, path: str = ":memory:") -> None:
        self.connection = sqlite3.connect(path)
        self.connection.execute("""
            CREATE TABLE IF NOT EXISTS market_line_snapshots (
                event_id TEXT NOT NULL,
                provider TEXT NOT NULL,
                retrieved_at TEXT NOT NULL,
                home_team TEXT NOT NULL,
                away_team TEXT NOT NULL,
                spread REAL NOT NULL,
                total REAL NOT NULL,
                handle_pct REAL,
                ticket_pct REAL,
                PRIMARY KEY (event_id, provider, retrieved_at)
            )
        """)
        self.connection.commit()

    def record(self, lines: Iterable[NFLMarketLine]) -> int:
        inserted = 0
        for line in lines:
            if line.spread is None or line.total is None:
                continue
            if line.retrieved_at.tzinfo is None or line.retrieved_at.utcoffset() is None:
                raise ValueError("market snapshot timestamp must be timezone-aware")
            cursor = self.connection.execute("""
                INSERT OR IGNORE INTO market_line_snapshots (
                    event_id, provider, retrieved_at, home_team, away_team,
                    spread, total, handle_pct, ticket_pct
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                line.event_id, line.provider, line.retrieved_at.astimezone(timezone.utc).isoformat(),
                line.home_team, line.away_team, line.spread, line.total,
                line.handle_pct, line.ticket_pct,
            ))
            inserted += cursor.rowcount
        self.connection.commit()
        return inserted

    def movement(self, event_id: str, provider: str) -> ObservedLineMovement | None:
        rows = self.connection.execute("""
            SELECT retrieved_at, spread, total, handle_pct, ticket_pct
            FROM market_line_snapshots
            WHERE event_id = ? AND provider = ?
            ORDER BY retrieved_at ASC
        """, (event_id, provider)).fetchall()
        if len(rows) < 2:
            return None
        first, latest = rows[0], rows[-1]
        first_at = datetime.fromisoformat(first[0]).astimezone(timezone.utc)
        latest_at = datetime.fromisoformat(latest[0]).astimezone(timezone.utc)
        return ObservedLineMovement(
            event_id=event_id, provider=provider,
            first_observed_at=first_at, latest_observed_at=latest_at,
            first_observed_spread=float(first[1]),
            latest_observed_spread=float(latest[1]),
            spread_change=float(latest[1]) - float(first[1]),
            first_observed_total=float(first[2]),
            latest_observed_total=float(latest[2]),
            total_change=float(latest[2]) - float(first[2]),
            first_handle_pct=first[3], latest_handle_pct=latest[3],
            first_ticket_pct=first[4], latest_ticket_pct=latest[4],
            sample_count=len(rows),
        )

    def close(self) -> None:
        self.connection.close()
