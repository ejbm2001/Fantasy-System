"""Per-source NFL polling cycle with durable cursors, health, and alerts.

This is an execution primitive, not permission to enable a vendor feed. The
entrypoint enforces contract, credential, enablement, and live-acceptance gates.
"""
from __future__ import annotations

import sqlite3
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from threading import RLock

from .alert_store import SQLiteAlertStore
from .data_ingestion import IngestionResult, NFLDataAdapter, normalize_updates
from .monitoring import OperationalAlert, PollFailure, RefreshResult, build_alerts
from .reliability import SQLiteSourceHealthRegistry, SourceHealth


class SQLitePollingStateStore:
    """Persist a successful-poll cursor per source; failures never advance it."""

    def __init__(self, database_path: str) -> None:
        if not database_path:
            raise ValueError("database_path is required")
        self._lock = RLock()
        self._db = sqlite3.connect(database_path, timeout=10, check_same_thread=False)
        self._db.execute("""CREATE TABLE IF NOT EXISTS source_cursors (
            source TEXT PRIMARY KEY,
            last_successful_poll_at TEXT NOT NULL
        )""")
        self._db.commit()

    @staticmethod
    def _time(value: datetime) -> str:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("cursor timestamps must be timezone-aware")
        return value.astimezone(timezone.utc).isoformat()

    def get_since(self, source: str, *, overlap: timedelta, now: datetime) -> datetime | None:
        if not source.strip() or overlap.total_seconds() < 0:
            raise ValueError("source is required and overlap cannot be negative")
        now_text = self._time(now)
        with self._lock:
            row = self._db.execute(
                "SELECT last_successful_poll_at FROM source_cursors WHERE source=?",
                (source,),
            ).fetchone()
        if row is None:
            return None
        cursor = datetime.fromisoformat(row[0])
        # Bound overlap so a corrupt/future cursor cannot make the adapter skip data.
        candidate = cursor - overlap
        return min(candidate, datetime.fromisoformat(now_text))

    def mark_success(self, source: str, *, at: datetime) -> None:
        if not source.strip():
            raise ValueError("source is required")
        stamp = self._time(at)
        with self._lock, self._db:
            self._db.execute(
                """INSERT INTO source_cursors(source, last_successful_poll_at)
                   VALUES (?, ?)
                   ON CONFLICT(source) DO UPDATE SET
                     last_successful_poll_at=excluded.last_successful_poll_at""",
                (source, stamp),
            )

    def snapshot(self) -> dict[str, datetime]:
        with self._lock:
            rows = self._db.execute(
                "SELECT source, last_successful_poll_at FROM source_cursors ORDER BY source"
            ).fetchall()
        return {source: datetime.fromisoformat(stamp) for source, stamp in rows}

    def close(self) -> None:
        with self._lock:
            self._db.close()


@dataclass(frozen=True)
class PollingCycle:
    refresh: RefreshResult
    alerts: tuple[OperationalAlert, ...]
    health: tuple[SourceHealth, ...]


class NFLPollingRunner:
    """Poll each adapter independently and commit only successful source cursors."""

    def __init__(
        self,
        *,
        state_store: SQLitePollingStateStore,
        health_registry: SQLiteSourceHealthRegistry,
        alert_store: SQLiteAlertStore,
        clock,
        overlap: timedelta = timedelta(minutes=15),
        max_age: timedelta = timedelta(hours=72),
    ) -> None:
        if overlap.total_seconds() < 0 or max_age.total_seconds() < 0:
            raise ValueError("polling windows cannot be negative")
        self._state = state_store
        self._health = health_registry
        self._alerts = alert_store
        self._clock = clock
        self._overlap = overlap
        self._max_age = max_age

    def run(self, adapters: Iterable[NFLDataAdapter]) -> PollingCycle:
        now = self._clock()
        if now.tzinfo is None or now.utcoffset() is None:
            raise ValueError("runner clock must return a timezone-aware datetime")
        now = now.astimezone(timezone.utc)
        attempted: list[str] = []
        succeeded: list[str] = []
        failed: list[PollFailure] = []
        updates = []
        health: list[SourceHealth] = []

        for adapter in adapters:
            source = adapter.source_name
            attempted.append(source)
            since = self._state.get_since(source, overlap=self._overlap, now=now)
            try:
                batch = tuple(adapter.fetch_updates(since=since))
                if any(item.source.casefold() != source.casefold() for item in batch):
                    raise ValueError("adapter returned mismatched source")
                # Commit cursor only after fetch and validation completed.
                self._state.mark_success(source, at=now)
                self._health.record_success(source, at=now)
                updates.extend(batch)
                succeeded.append(source)
            except Exception as exc:
                self._health.record_failure(source, at=now, error=exc)
                failed.append(PollFailure(source=source, error_type=type(exc).__name__))
            health.append(self._health.snapshot(source, now=now))

        ingestion = normalize_updates(updates, now=now, max_age=self._max_age)
        refresh = RefreshResult(
            started_at=now,
            completed_at=now,
            attempted_sources=tuple(attempted),
            successful_sources=tuple(succeeded),
            failed_sources=tuple(failed),
            ingestion=ingestion,
        )
        alerts = build_alerts(refresh, health=health)
        self._alerts.upsert_many(alerts, seen_at=now)
        return PollingCycle(refresh=refresh, alerts=alerts, health=tuple(health))
