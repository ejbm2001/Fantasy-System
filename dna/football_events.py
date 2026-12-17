"""NFL injury, transaction, depth-chart and coaching event ingestion."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from hashlib import sha256
from collections.abc import Iterable
from typing import Protocol

from .football_ingestion import _timestamp
from .warehouse import HistoricalWarehouse

EVENT_TYPES = {
    "injury_status", "practice_participation", "roster_transaction",
    "depth_chart_change", "team_assignment", "coaching_change",
    "suspension_status", "return_to_play",
}
INJURY_STATUSES = {
    "healthy", "questionable", "doubtful", "out", "injured_reserve",
    "physically_unable_to_perform", "limited_practice", "full_practice",
    "did_not_practice", "unknown",
}


@dataclass(frozen=True)
class FootballEvent:
    provider_id: str
    source_event_id: str
    source_url: str
    event_type: str
    entity_type: str
    entity_id: str
    entity_name: str
    team_id: str
    team_name: str
    status: str
    event_at: str
    retrieved_at: str
    season: int
    week: int | None
    details: tuple[tuple[str, str], ...] = ()
    related_entity_id: str | None = None
    related_entity_name: str | None = None
    correction_of: str | None = None

    def validate(self, expected_provider: str, as_of: str) -> None:
        required = (self.provider_id, self.source_event_id, self.source_url,
                    self.event_type, self.entity_type, self.entity_id,
                    self.entity_name, self.team_id, self.team_name, self.status)
        if any(not value.strip() for value in required):
            raise ValueError("Event source, type, entity, team and status are required.")
        if self.provider_id != expected_provider:
            raise ValueError("Event provider does not match adapter identity.")
        if self.event_type not in EVENT_TYPES:
            raise ValueError(f"Unsupported event type: {self.event_type}")
        if self.entity_type not in {"player", "team", "coach", "staff"}:
            raise ValueError("Unsupported event entity type.")
        event_at = _timestamp(self.event_at, "event_at")
        retrieved_at = _timestamp(self.retrieved_at, "retrieved_at")
        cutoff = _timestamp(as_of, "as_of")
        if retrieved_at < event_at:
            raise ValueError("Event retrieval cannot precede its event timestamp.")
        if retrieved_at > cutoff:
            raise ValueError("Event retrieval is later than the ingestion cutoff.")
        if self.season < 2000 or (self.week is not None and not 1 <= self.week <= 18):
            raise ValueError("Season or NFL week is outside supported bounds.")
        if self.event_type in {"injury_status", "practice_participation", "return_to_play"}:
            if self.status not in INJURY_STATUSES:
                raise ValueError("Unrecognized injury/practice status.")
        if len({key for key, _ in self.details}) != len(self.details):
            raise ValueError("Duplicate event detail keys are not allowed.")
        if any(not key.strip() for key, _ in self.details):
            raise ValueError("Event detail keys cannot be blank.")


class FootballEventAdapter(Protocol):
    provider_id: str

    def fetch_football_events(self, *, as_of: str) -> Iterable[FootballEvent]:
        """Fetch normalized public football events from an authorized source."""
        ...


def _event_id(provider_id: str, source_event_id: str) -> str:
    return sha256(f"{provider_id}|{source_event_id}".encode()).hexdigest()


def ingest_football_events(adapter: FootballEventAdapter,
                           warehouse: HistoricalWarehouse, *,
                           as_of: str) -> dict:
    _timestamp(as_of, "as_of")
    provider_id = getattr(adapter, "provider_id", "")
    if not provider_id or not provider_id.strip():
        raise ValueError("Adapter must declare provider_id.")
    accepted = rejected = 0
    errors: list[dict] = []
    for index, event in enumerate(adapter.fetch_football_events(as_of=as_of)):
        try:
            event.validate(provider_id, as_of)
            payload = asdict(event)
            snapshot_id = _event_id(provider_id, event.source_event_id)
            warehouse.append_snapshot(
                snapshot_id=snapshot_id, provider_id=provider_id,
                source_event_id=event.source_event_id,
                retrieved_at=event.retrieved_at, payload=payload)
            warehouse.append_event(
                event_id=_event_id(provider_id, event.source_event_id + "|event"),
                snapshot_id=snapshot_id, event_type=event.event_type,
                entity_type=event.entity_type, entity_id=event.entity_id,
                entity_name=event.entity_name, team_id=event.team_id,
                team_name=event.team_name, status=event.status,
                event_at=event.event_at, retrieved_at=event.retrieved_at,
                details=dict(event.details), related_entity_id=event.related_entity_id,
                related_entity_name=event.related_entity_name,
                season=event.season, week=event.week, correction_of=event.correction_of)
            accepted += 1
        except Exception as exc:
            rejected += 1
            errors.append({"record_index": index, "reason": str(exc)})
    return {
        "provider_id": provider_id, "as_of": as_of,
        "records_received": accepted + rejected,
        "records_accepted": accepted, "records_rejected": rejected,
        "errors": errors,
        "status": "completed_with_rejections" if rejected else "completed",
    }
