"""Bounded retry handling and source-health tracking for NFL feeds."""
from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from enum import Enum
import sqlite3
from threading import RLock
from typing import TypeAlias

from .http_adapter import ProviderRequestError, Transport

Sleep: TypeAlias = Callable[[float], None]


@dataclass(frozen=True)
class RetryPolicy:
    max_attempts: int = 3
    base_delay_seconds: float = 0.5
    max_delay_seconds: float = 30.0

    def __post_init__(self) -> None:
        if self.max_attempts < 1:
            raise ValueError("max_attempts must be at least one")
        if self.base_delay_seconds < 0 or self.max_delay_seconds < 0:
            raise ValueError("retry delays cannot be negative")
        if self.base_delay_seconds > self.max_delay_seconds:
            raise ValueError("base delay cannot exceed max delay")


def retrying_transport(
    transport: Transport,
    *,
    policy: RetryPolicy = RetryPolicy(),
    sleep: Sleep,
) -> Transport:
    """Wrap a transport with bounded retries for transient provider failures.

    Retries only explicitly retryable ProviderRequestError instances. A
    Retry-After value larger than the configured maximum is honored by
    stopping and surfacing the error rather than retrying too early.
    """
    def request(url: str, headers: Mapping[str, str], timeout: float) -> bytes:
        attempt = 1
        while True:
            try:
                return transport(url, headers, timeout)
            except ProviderRequestError as exc:
                if not exc.retryable or attempt >= policy.max_attempts:
                    raise
                if exc.retry_after_seconds is not None:
                    delay = exc.retry_after_seconds
                    if delay > policy.max_delay_seconds:
                        raise
                else:
                    delay = min(
                        policy.base_delay_seconds * (2 ** (attempt - 1)),
                        policy.max_delay_seconds,
                    )
                if delay > 0:
                    sleep(delay)
                attempt += 1

    return request


class SourceHealthState(str, Enum):
    UNKNOWN = "unknown"
    HEALTHY = "healthy"
    DEGRADED = "degraded"
    FAILED = "failed"
    STALE = "stale"


@dataclass(frozen=True)
class SourceHealth:
    source: str
    state: SourceHealthState
    checked_at: datetime
    last_success_at: datetime | None
    consecutive_failures: int
    last_error: str | None


class SourceHealthRegistry:
    """In-memory health snapshot registry; persistence/alert delivery are external."""

    def __init__(
        self,
        *,
        stale_after: timedelta = timedelta(hours=2),
        failed_after: int = 3,
    ) -> None:
        if stale_after.total_seconds() < 0 or failed_after < 1:
            raise ValueError("invalid source-health thresholds")
        self._stale_after = stale_after
        self._failed_after = failed_after
        self._lock = RLock()
        self._success: dict[str, datetime] = {}
        self._failures: dict[str, int] = {}
        self._errors: dict[str, str] = {}

    @staticmethod
    def _validate_time(value: datetime) -> None:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("health timestamps must be timezone-aware")

    def record_success(self, source: str, *, at: datetime) -> SourceHealth:
        self._validate_time(at)
        if not source.strip():
            raise ValueError("source is required")
        with self._lock:
            self._success[source] = at.astimezone(timezone.utc)
            self._failures[source] = 0
            self._errors.pop(source, None)
        return self.snapshot(source, now=at)

    def record_failure(
        self, source: str, *, at: datetime, error: BaseException
    ) -> SourceHealth:
        self._validate_time(at)
        if not source.strip():
            raise ValueError("source is required")
        # Store only the exception type, never arbitrary text that may contain
        # URLs, response bodies, request headers, or credentials.
        safe_error = type(error).__name__
        if isinstance(error, ProviderRequestError) and error.status_code is not None:
            safe_error = f"ProviderRequestError:HTTP_{error.status_code}"
        with self._lock:
            self._failures[source] = self._failures.get(source, 0) + 1
            self._errors[source] = safe_error
        return self.snapshot(source, now=at)

    def snapshot(self, source: str, *, now: datetime) -> SourceHealth:
        self._validate_time(now)
        with self._lock:
            last_success = self._success.get(source)
            failures = self._failures.get(source, 0)
            error = self._errors.get(source)
        if failures >= self._failed_after:
            state = SourceHealthState.FAILED
        elif last_success is None:
            state = SourceHealthState.DEGRADED if failures else SourceHealthState.UNKNOWN
        elif now.astimezone(timezone.utc) - last_success > self._stale_after:
            state = SourceHealthState.STALE
        elif failures:
            state = SourceHealthState.DEGRADED
        else:
            state = SourceHealthState.HEALTHY
        return SourceHealth(
            source=source,
            state=state,
            checked_at=now,
            last_success_at=last_success,
            consecutive_failures=failures,
            last_error=error,
        )


class SQLiteSourceHealthRegistry:
    """Durable source-health registry backed by SQLite.

    The database stores only timestamps, failure counts, and sanitized error
    labels. It never stores provider payloads, request headers, or credentials.
    """

    def __init__(
        self,
        database_path: str,
        *,
        stale_after: timedelta = timedelta(hours=2),
        failed_after: int = 3,
    ) -> None:
        if not database_path:
            raise ValueError("database_path is required")
        if stale_after.total_seconds() < 0 or failed_after < 1:
            raise ValueError("invalid source-health thresholds")
        self._stale_after = stale_after
        self._failed_after = failed_after
        self._lock = RLock()
        self._db = sqlite3.connect(database_path, timeout=10, check_same_thread=False)
        self._db.execute(
            """CREATE TABLE IF NOT EXISTS source_health (
                source TEXT PRIMARY KEY,
                last_success_at TEXT,
                consecutive_failures INTEGER NOT NULL,
                last_error TEXT
            )"""
        )
        self._db.commit()

    @staticmethod
    def _validate(source: str, at: datetime) -> None:
        if not source.strip():
            raise ValueError("source is required")
        if at.tzinfo is None or at.utcoffset() is None:
            raise ValueError("health timestamps must be timezone-aware")

    @staticmethod
    def _safe_error(error: BaseException) -> str:
        if isinstance(error, ProviderRequestError) and error.status_code is not None:
            return f"ProviderRequestError:HTTP_{error.status_code}"
        return type(error).__name__

    def record_success(self, source: str, *, at: datetime) -> SourceHealth:
        self._validate(source, at)
        with self._lock, self._db:
            self._db.execute(
                """INSERT INTO source_health
                   (source, last_success_at, consecutive_failures, last_error)
                   VALUES (?, ?, 0, NULL)
                   ON CONFLICT(source) DO UPDATE SET
                     last_success_at=excluded.last_success_at,
                     consecutive_failures=0, last_error=NULL""",
                (source, at.astimezone(timezone.utc).isoformat()),
            )
        return self.snapshot(source, now=at)

    def record_failure(
        self, source: str, *, at: datetime, error: BaseException
    ) -> SourceHealth:
        self._validate(source, at)
        safe_error = self._safe_error(error)
        with self._lock, self._db:
            self._db.execute(
                """INSERT INTO source_health
                   (source, last_success_at, consecutive_failures, last_error)
                   VALUES (?, NULL, 1, ?)
                   ON CONFLICT(source) DO UPDATE SET
                     consecutive_failures=source_health.consecutive_failures + 1,
                     last_error=excluded.last_error""",
                (source, safe_error),
            )
        return self.snapshot(source, now=at)

    def snapshot(self, source: str, *, now: datetime) -> SourceHealth:
        if now.tzinfo is None or now.utcoffset() is None:
            raise ValueError("health timestamps must be timezone-aware")
        with self._lock:
            row = self._db.execute(
                """SELECT last_success_at, consecutive_failures, last_error
                   FROM source_health WHERE source=?""",
                (source,),
            ).fetchone()
        last_success = (
            datetime.fromisoformat(row[0]) if row and row[0] else None
        )
        failures = row[1] if row else 0
        error = row[2] if row else None
        if failures >= self._failed_after:
            state = SourceHealthState.FAILED
        elif last_success is None:
            state = SourceHealthState.DEGRADED if failures else SourceHealthState.UNKNOWN
        elif now.astimezone(timezone.utc) - last_success > self._stale_after:
            state = SourceHealthState.STALE
        elif failures:
            state = SourceHealthState.DEGRADED
        else:
            state = SourceHealthState.HEALTHY
        return SourceHealth(source, state, now, last_success, failures, error)

    def close(self) -> None:
        with self._lock:
            self._db.close()


class HealthTrackedAdapter:
    """Wrap an adapter so every poll updates a shared source-health registry."""

    def __init__(self, adapter, registry: SourceHealthRegistry, *, clock: Callable[[], datetime]):
        self._adapter = adapter
        self._registry = registry
        self._clock = clock

    @property
    def source_name(self) -> str:
        return self._adapter.source_name

    def fetch_updates(self, *, since: datetime | None = None):
        try:
            updates = tuple(self._adapter.fetch_updates(since=since))
        except Exception as exc:
            self._registry.record_failure(self.source_name, at=self._clock(), error=exc)
            raise
        self._registry.record_success(self.source_name, at=self._clock())
        return updates
