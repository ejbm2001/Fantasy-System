"""Scheduled-refresh orchestration and deterministic operational alert rules.

This layer is provider-agnostic. It polls each adapter independently, preserves
partial success, and never treats a failed poll as an empty successful feed.
It creates alert records only; delivery to email/SMS/chat is intentionally
left to an explicitly authorized notification integration.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from collections.abc import Iterable

from .data_ingestion import IngestionConflict, IngestionResult, NFLDataAdapter, RawNFLUpdate, normalize_updates
from .models import EventKind, NFLSignal
from .contract_monitoring import ContractChange
from .reliability import (
    HealthTrackedAdapter, SourceHealth, SourceHealthRegistry, SourceHealthState,
)


@dataclass(frozen=True)
class PollFailure:
    source: str
    error_type: str


@dataclass(frozen=True)
class RefreshResult:
    started_at: datetime
    completed_at: datetime
    attempted_sources: tuple[str, ...]
    successful_sources: tuple[str, ...]
    failed_sources: tuple[PollFailure, ...]
    ingestion: IngestionResult

    @property
    def partial(self) -> bool:
        return bool(self.failed_sources) and bool(self.successful_sources)

    @property
    def wholly_failed(self) -> bool:
        return bool(self.attempted_sources) and not self.successful_sources


def refresh_adapters(
    adapters: Iterable[NFLDataAdapter],
    *,
    now: datetime,
    since: datetime | None = None,
    registry: SourceHealthRegistry | None = None,
    max_age: timedelta = timedelta(hours=72),
) -> RefreshResult:
    """Poll sources independently and normalize only successfully fetched data."""
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must be timezone-aware")
    if since is not None and (since.tzinfo is None or since.utcoffset() is None):
        raise ValueError("since must be timezone-aware")

    started_at = now.astimezone(timezone.utc)
    attempted: list[str] = []
    succeeded: list[str] = []
    failures: list[PollFailure] = []
    updates: list[RawNFLUpdate] = []

    for adapter in adapters:
        source = adapter.source_name
        attempted.append(source)
        tracked = (
            HealthTrackedAdapter(adapter, registry, clock=lambda: now)
            if registry is not None else adapter
        )
        try:
            batch = tuple(tracked.fetch_updates(since=since))
            for update in batch:
                if update.source.casefold() != source.casefold():
                    raise ValueError("adapter returned mismatched source")
            updates.extend(batch)
            succeeded.append(source)
        except Exception as exc:
            # Store only the exception class; do not leak URLs, payloads, or keys.
            failures.append(PollFailure(source=source, error_type=type(exc).__name__))

    ingestion = normalize_updates(updates, now=now, max_age=max_age)
    return RefreshResult(
        started_at=started_at,
        completed_at=now.astimezone(timezone.utc),
        attempted_sources=tuple(attempted),
        successful_sources=tuple(succeeded),
        failed_sources=tuple(failures),
        ingestion=ingestion,
    )


@dataclass(frozen=True)
class OperationalAlert:
    alert_id: str
    category: str
    severity: str
    source: str
    summary: str
    occurred_at: datetime
    related_event_id: str | None = None


def _alert_id(category: str, source: str, identity: str) -> str:
    raw = "\x1f".join((category, source.casefold(), identity)).encode("utf-8")
    return "dna-alert-" + sha256(raw).hexdigest()[:20]


def build_alerts(
    refresh: RefreshResult,
    *,
    health: Iterable[SourceHealth] = (),
    contract_changes: Iterable[ContractChange] = (),
) -> tuple[OperationalAlert, ...]:
    """Create stable, deduplicable alerts from event and operational evidence."""
    alerts: list[OperationalAlert] = []
    important = {
        EventKind.INJURY: ("player_status_change", "high"),
        EventKind.RETURN: ("player_status_change", "high"),
        EventKind.TRANSACTION: ("roster_transaction", "high"),
        EventKind.ROLE_CHANGE: ("role_change", "high"),
        EventKind.COACHING_CHANGE: ("coaching_change", "medium"),
        EventKind.UNDERPERFORMANCE: ("performance_watch", "low"),
    }
    signals: tuple[NFLSignal, ...] = refresh.ingestion.signals
    for signal in signals:
        rule = important.get(signal.kind)
        if rule is None:
            continue
        category, severity = rule
        summary = f"{signal.kind.value.replace('_', ' ').title()}: {signal.player_name} ({signal.team})"
        alerts.append(OperationalAlert(
            _alert_id(category, "event", signal.event_id), category, severity,
            "event_feed", summary, signal.occurred_at, signal.event_id,
        ))

    for change in contract_changes:
        identity = f"{change.player_id}:{change.event_kind.value}:{change.current.signed_at.isoformat()}"
        alerts.append(OperationalAlert(
            _alert_id("contract_change", change.current.evidence.source, identity),
            "contract_change", "medium", change.current.evidence.source,
            (f"Contract change for {change.player_name} ({change.team}): "
             f"{change.change_class.value}; production effect remains unproven."),
            change.current.signed_at,
        ))

    for failure in refresh.failed_sources:
        alerts.append(OperationalAlert(
            _alert_id("source_poll_failed", failure.source, failure.error_type),
            "source_poll_failed", "high", failure.source,
            f"Feed refresh failed ({failure.error_type}); no empty-feed conclusion was recorded.",
            refresh.completed_at,
        ))

    for item in health:
        if item.state in (SourceHealthState.DEGRADED, SourceHealthState.FAILED, SourceHealthState.STALE):
            alerts.append(OperationalAlert(
                _alert_id("source_health", item.source, item.state.value),
                "source_health", "high" if item.state is SourceHealthState.FAILED else "medium",
                item.source, f"Source health is {item.state.value}.",
                item.checked_at,
            ))

    for conflict in refresh.ingestion.conflicts:
        alerts.append(OperationalAlert(
            _alert_id("evidence_conflict", "ingestion", conflict.event_key),
            "evidence_conflict", "high", "ingestion",
            "Conflicting source statements require review: " + " | ".join(conflict.statements),
            refresh.completed_at,
        ))

    # A failed feed and a health snapshot can describe the same incident.
    # Stable IDs allow downstream stores to upsert/deduplicate safely.
    unique: dict[str, OperationalAlert] = {}
    for alert in alerts:
        unique.setdefault(alert.alert_id, alert)
    return tuple(unique.values())
