"""Provider-neutral NFL event ingestion with freshness and provenance guards.

This module defines the adapter contract and safe normalization boundary. It
does not fetch live NFL data; concrete licensed/approved provider adapters are
separate integrations.
"""
from __future__ import annotations

from collections.abc import Iterable
from typing import Protocol
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from hashlib import sha256

from .models import EventKind, EvidenceRecord, EvidenceStatus, NFLSignal


@dataclass(frozen=True)
class RawNFLUpdate:
    source: str
    source_record_id: str
    kind: EventKind
    player_name: str
    team: str
    occurred_at: datetime
    retrieved_at: datetime
    status: EvidenceStatus
    statement: str
    source_url: str | None = None

    def __post_init__(self) -> None:
        if not all(value.strip() for value in (
            self.source, self.source_record_id, self.player_name,
            self.team, self.statement,
        )):
            raise ValueError("source, record ID, player, team, and statement are required")
        for name, value in (("occurred_at", self.occurred_at),
                            ("retrieved_at", self.retrieved_at)):
            if value.tzinfo is None or value.utcoffset() is None:
                raise ValueError(f"{name} must be timezone-aware")
        if self.source_url is not None and not self.source_url.startswith(("https://", "http://")):
            raise ValueError("source_url must be an HTTP(S) URL")


class NFLDataAdapter(Protocol):
    """Contract implemented by an NFL data provider integration."""

    @property
    def source_name(self) -> str: ...

    def fetch_updates(self, *, since: datetime | None = None) -> Iterable[RawNFLUpdate]: ...


@dataclass(frozen=True)
class IngestionConflict:
    event_key: str
    evidence_ids: tuple[str, ...]
    statements: tuple[str, ...]


@dataclass(frozen=True)
class IngestionResult:
    signals: tuple[NFLSignal, ...]
    evidence: tuple[EvidenceRecord, ...]
    duplicates_ignored: int
    rejected: tuple[str, ...]
    conflicts: tuple[IngestionConflict, ...]


def _digest(*parts: str) -> str:
    payload = "\x1f".join(parts).encode("utf-8")
    return sha256(payload).hexdigest()[:24]


def _event_key(update: RawNFLUpdate) -> str:
    return _digest(
        update.kind.value,
        update.player_name.strip().casefold(),
        update.team.strip().casefold(),
        update.occurred_at.astimezone(timezone.utc).isoformat(),
    )


def normalize_updates(
    updates: Iterable[RawNFLUpdate],
    *,
    now: datetime,
    max_age: timedelta = timedelta(hours=72),
    max_future_skew: timedelta = timedelta(minutes=10),
) -> IngestionResult:
    """Normalize source updates; stale claims become UNKNOWN, never silently current.

    Repeated provider records are deduplicated by (source, source_record_id).
    Distinct sources reporting materially different statements for the same
    event are returned as conflicts for downstream review.
    """
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must be timezone-aware")
    if max_age.total_seconds() < 0 or max_future_skew.total_seconds() < 0:
        raise ValueError("freshness windows cannot be negative")

    accepted: list[tuple[str, RawNFLUpdate, EvidenceRecord]] = []
    rejected: list[str] = []
    seen: set[tuple[str, str]] = set()
    duplicates = 0

    for update in updates:
        dedupe_key = (update.source.casefold(), update.source_record_id)
        if dedupe_key in seen:
            duplicates += 1
            continue
        seen.add(dedupe_key)

        age = now.astimezone(timezone.utc) - update.retrieved_at.astimezone(timezone.utc)
        future_event = update.occurred_at > now + max_future_skew
        if age < -max_future_skew:
            rejected.append(
                f"{update.source}/{update.source_record_id}: retrieval timestamp is in the future"
            )
            continue
        if future_event:
            rejected.append(
                f"{update.source}/{update.source_record_id}: event timestamp is implausibly in the future"
            )
            continue

        status = update.status
        if age > max_age:
            status = EvidenceStatus.UNKNOWN

        evidence_id = f"ev-{_digest(update.source, update.source_record_id)}"
        evidence = EvidenceRecord(
            evidence_id=evidence_id,
            status=status,
            source=update.source,
            retrieved_at=update.retrieved_at,
            statement=update.statement,
            source_url=update.source_url,
        )
        accepted.append((_event_key(update), update, evidence))

    grouped: dict[str, list[tuple[RawNFLUpdate, EvidenceRecord]]] = {}
    for key, update, evidence in accepted:
        grouped.setdefault(key, []).append((update, evidence))

    signals: list[NFLSignal] = []
    evidence_records: list[EvidenceRecord] = []
    conflicts: list[IngestionConflict] = []

    for key, rows in grouped.items():
        statements = tuple(dict.fromkeys(row[0].statement for row in rows))
        evidence_ids = tuple(row[1].evidence_id for row in rows)
        evidence_records.extend(row[1] for row in rows)
        first = rows[0][0]
        signals.append(NFLSignal(
            event_id=f"evt-{key}",
            kind=first.kind,
            player_name=first.player_name,
            team=first.team,
            occurred_at=first.occurred_at,
            evidence_ids=evidence_ids,
        ))
        if len(statements) > 1:
            conflicts.append(IngestionConflict(
                event_key=key,
                evidence_ids=evidence_ids,
                statements=statements,
            ))

    return IngestionResult(
        signals=tuple(signals),
        evidence=tuple(evidence_records),
        duplicates_ignored=duplicates,
        rejected=tuple(rejected),
        conflicts=tuple(conflicts),
    )


def ingest_from_adapters(
    adapters: Iterable[NFLDataAdapter],
    *,
    now: datetime,
    since: datetime | None = None,
    max_age: timedelta = timedelta(hours=72),
) -> IngestionResult:
    """Collect updates from configured adapters and normalize them.

    Adapter errors are allowed to propagate to the caller so operational
    monitoring can record source outages instead of disguising them as empty
    successful scans.
    """
    if since is not None and (since.tzinfo is None or since.utcoffset() is None):
        raise ValueError("since must be timezone-aware")
    updates: list[RawNFLUpdate] = []
    for adapter in adapters:
        batch = tuple(adapter.fetch_updates(since=since))
        for update in batch:
            if update.source.casefold() != adapter.source_name.casefold():
                raise ValueError(
                    f"adapter {adapter.source_name!r} returned mismatched source {update.source!r}"
                )
        updates.extend(batch)
    return normalize_updates(updates, now=now, max_age=max_age)
