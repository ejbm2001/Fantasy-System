"""Live-event intake, normalization and refresh routing for D.N.A.

This is a deterministic provider-neutral event pipeline. It accepts normalized
events from authorized adapters; it does not poll external feeds itself.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from hashlib import sha256
import json
from typing import Literal

EventType = Literal[
    "injury", "inactive", "transaction", "depth_chart", "usage",
    "coaching_change", "weather", "market", "team_performance",
]
EventStatus = Literal["verified", "projected", "assumption", "unknown"]
Severity = Literal["critical", "high", "medium", "low", "informational"]

EVENT_ROUTES: dict[str, tuple[str, ...]] = {
    "injury": ("injury_domino", "player_usage", "player_team_cascade", "lineup_safety"),
    "inactive": ("injury_domino", "player_usage", "player_team_cascade", "lineup_safety"),
    "transaction": ("depth_chart", "player_usage", "player_team_cascade", "waiver_intelligence"),
    "depth_chart": ("player_usage", "injury_domino", "player_team_cascade", "lineup_safety"),
    "usage": ("player_usage", "game_script", "player_team_cascade", "prediction_ledger"),
    "coaching_change": ("coaching_change", "player_usage", "game_script", "player_team_cascade"),
    "weather": ("weather", "game_script", "kicker_gate", "player_team_cascade"),
    "market": ("market_movement", "game_script", "prediction_ledger"),
    "team_performance": ("game_script", "divisional_pattern", "opponent_weakness", "prediction_ledger"),
}


@dataclass(frozen=True)
class FootballEvent:
    event_id: str
    event_type: EventType
    subject_id: str
    subject_name: str
    team: str
    headline: str
    status: EventStatus
    severity: Severity
    source: str
    source_event_id: str
    observed_at: str
    received_at: str
    effective_at: str | None = None
    affected_entities: tuple[str, ...] = ()
    payload: tuple[tuple[str, str], ...] = ()
    confidence: float | None = None

    def validate(self) -> None:
        required = (self.event_id, self.subject_id, self.subject_name, self.team,
                    self.headline, self.source, self.source_event_id)
        if any(not value.strip() for value in required):
            raise ValueError("Event identity, subject, team, headline and source fields are required.")
        if self.event_type not in EVENT_ROUTES:
            raise ValueError("Unsupported football event type.")
        if self.status not in ("verified", "projected", "assumption", "unknown"):
            raise ValueError("Unsupported event evidence status.")
        if self.severity not in ("critical", "high", "medium", "low", "informational"):
            raise ValueError("Unsupported event severity.")
        if self.status == "verified" and not self.source.strip():
            raise ValueError("Verified events require a source.")
        if self.confidence is not None and not 0 <= self.confidence <= 1:
            raise ValueError("Event confidence must be between 0 and 1.")
        for field in (self.observed_at, self.received_at):
            parsed = datetime.fromisoformat(field.replace("Z", "+00:00"))
            if parsed.tzinfo is None:
                raise ValueError("Event timestamps must include a timezone.")
        if self.effective_at:
            parsed = datetime.fromisoformat(self.effective_at.replace("Z", "+00:00"))
            if parsed.tzinfo is None:
                raise ValueError("effective_at must include a timezone.")


def _fingerprint(event: FootballEvent) -> str:
    # Exclude receipt time so provider retries remain idempotent.
    data = asdict(event)
    data.pop("received_at", None)
    raw = json.dumps(data, sort_keys=True, separators=(",", ":"))
    return sha256(raw.encode("utf-8")).hexdigest()


def build_event_intake_report(
    events: tuple[FootballEvent, ...],
    *,
    as_of: str,
    stale_after_minutes: int = 180,
) -> dict:
    """Deduplicate events, surface source conflicts and route affected modules."""
    reference = datetime.fromisoformat(as_of.replace("Z", "+00:00"))
    if reference.tzinfo is None:
        raise ValueError("as_of must include a timezone.")
    if stale_after_minutes < 0:
        raise ValueError("stale_after_minutes cannot be negative.")

    unique: dict[str, FootballEvent] = {}
    fingerprints: dict[str, str] = {}
    conflicts: list[dict] = []
    duplicates: list[str] = []
    stale: list[str] = []
    future: list[str] = []
    for event in events:
        event.validate()
        fingerprint = _fingerprint(event)
        if event.event_id in fingerprints:
            if fingerprints[event.event_id] == fingerprint:
                duplicates.append(event.event_id)
            else:
                conflicts.append({
                    "event_id": event.event_id,
                    "reason": "same event_id received with conflicting normalized content",
                    "first_fingerprint": fingerprints[event.event_id],
                    "conflicting_fingerprint": fingerprint,
                })
            continue
        fingerprints[event.event_id] = fingerprint
        unique[event.event_id] = event
        observed = datetime.fromisoformat(event.observed_at.replace("Z", "+00:00"))
        age = reference - observed
        if age < timedelta(0):
            future.append(event.event_id)
        elif age > timedelta(minutes=stale_after_minutes):
            stale.append(event.event_id)

    routes: dict[str, set[str]] = {}
    for event in unique.values():
        for module in EVENT_ROUTES[event.event_type]:
            routes.setdefault(module, set()).add(event.event_id)

    routed = []
    for event in unique.values():
        routed.append({
            "event": asdict(event),
            "refresh_modules": list(EVENT_ROUTES[event.event_type]),
            "requires_human_confirmation": event.status != "verified" or event.severity in ("critical", "high"),
            "stale": event.event_id in stale,
            "future_dated": event.event_id in future,
        })

    return {
        "as_of": as_of,
        "accepted_event_count": len(unique),
        "duplicate_event_ids": duplicates,
        "conflicts": conflicts,
        "stale_event_ids": stale,
        "future_dated_event_ids": future,
        "routed_events": routed,
        "module_refresh_queue": [
            {"module": module, "trigger_event_ids": sorted(event_ids)}
            for module, event_ids in sorted(routes.items())
        ],
        "intake_status": "needs_conflict_resolution" if conflicts else ("needs_freshness_review" if stale or future else "ready_for_downstream_review"),
        "guardrails": [
            "Provider adapters must authenticate and normalize source payloads before intake.",
            "Idempotency uses event_id plus normalized content; conflicting reuse is surfaced, never silently overwritten.",
            "Receipt time does not make old source information fresh; observed_at drives freshness checks.",
            "Projected, assumed and unknown events are not promoted to verified facts.",
            "Critical and high-severity events, and all non-verified events, require human confirmation.",
            "A refresh route is a request for downstream reevaluation, not proof that a projection changed.",
            "Do not combine events across teams, leagues or provider identities without explicit identity validation.",
            "No fantasy points, lineup decisions or win probabilities are calculated by event intake.",
        ],
        "limitations": [
            "This module does not connect to news, injury, transaction, tracking, weather or market APIs.",
            "Persistent queues, scheduled polling, webhook delivery, retries and dead-letter handling require deployment infrastructure.",
        ],
    }
