"""Durable, deduplicated storage for operational alert records."""
from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from threading import RLock
from collections.abc import Iterable

from .monitoring import OperationalAlert


class SQLiteAlertStore:
    """Persist alert history without storing provider payloads or credentials.

    Repeated upserts retain first_seen_at, refresh last_seen_at, and increment
    occurrence_count. The stable alert_id is the idempotency key.
    """

    def __init__(self, database_path: str) -> None:
        if not database_path:
            raise ValueError("database_path is required")
        self._lock = RLock()
        self._db = sqlite3.connect(database_path, timeout=10, check_same_thread=False)
        self._db.execute("""CREATE TABLE IF NOT EXISTS operational_alerts (
            alert_id TEXT PRIMARY KEY, category TEXT NOT NULL, severity TEXT NOT NULL,
            source TEXT NOT NULL, summary TEXT NOT NULL, occurred_at TEXT NOT NULL,
            related_event_id TEXT, first_seen_at TEXT NOT NULL, last_seen_at TEXT NOT NULL,
            occurrence_count INTEGER NOT NULL CHECK (occurrence_count >= 1)
        )""")
        self._db.commit()

    @staticmethod
    def _time(value: datetime) -> str:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("alert timestamps must be timezone-aware")
        return value.astimezone(timezone.utc).isoformat()

    def upsert_many(self, alerts: Iterable[OperationalAlert], *, seen_at: datetime) -> int:
        seen = self._time(seen_at)
        rows = []
        for alert in alerts:
            occurred = self._time(alert.occurred_at)
            if not alert.alert_id or not alert.category or not alert.source:
                raise ValueError("alert ID, category, and source are required")
            rows.append((alert.alert_id, alert.category, alert.severity, alert.source,
                         alert.summary, occurred, alert.related_event_id, seen, seen))
        with self._lock, self._db:
            self._db.executemany("""INSERT INTO operational_alerts
                (alert_id, category, severity, source, summary, occurred_at,
                 related_event_id, first_seen_at, last_seen_at, occurrence_count)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1)
                ON CONFLICT(alert_id) DO UPDATE SET
                  severity=excluded.severity, summary=excluded.summary,
                  last_seen_at=excluded.last_seen_at,
                  occurrence_count=operational_alerts.occurrence_count + 1""", rows)
        return len(rows)

    def list_alerts(self, *, limit: int = 100) -> tuple[dict, ...]:
        if limit < 1:
            raise ValueError("limit must be positive")
        with self._lock:
            rows = self._db.execute("""SELECT alert_id, category, severity, source,
                summary, occurred_at, related_event_id, first_seen_at, last_seen_at,
                occurrence_count FROM operational_alerts
                ORDER BY last_seen_at DESC, alert_id LIMIT ?""", (limit,)).fetchall()
        names = ("alert_id", "category", "severity", "source", "summary",
                 "occurred_at", "related_event_id", "first_seen_at", "last_seen_at",
                 "occurrence_count")
        return tuple(dict(zip(names, row)) for row in rows)

    def close(self) -> None:
        with self._lock:
            self._db.close()
