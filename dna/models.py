"""Canonical evidence and NFL event models.

These models preserve provenance and distinguish facts from hypotheses.
They intentionally do not manufacture fantasy projections or win probabilities.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum


class EvidenceStatus(StrEnum):
    VERIFIED = "verified"
    INFERRED = "inferred"
    UNKNOWN = "unknown"


class EventKind(StrEnum):
    INJURY = "injury"
    RETURN = "return"
    TRANSACTION = "transaction"
    ROLE_CHANGE = "role_change"
    UNDERPERFORMANCE = "underperformance"
    COACHING_CHANGE = "coaching_change"


@dataclass(frozen=True)
class EvidenceRecord:
    evidence_id: str
    status: EvidenceStatus
    source: str
    retrieved_at: datetime
    statement: str
    source_url: str | None = None
    observed_at: datetime | None = None

    def __post_init__(self) -> None:
        if not self.evidence_id.strip():
            raise ValueError("evidence_id must not be empty")
        if not self.source.strip():
            raise ValueError("source must not be empty")
        if not self.statement.strip():
            raise ValueError("statement must not be empty")
        if self.retrieved_at.tzinfo is None or self.retrieved_at.utcoffset() is None:
            raise ValueError("retrieved_at must be timezone-aware")
        if self.observed_at is not None:
            if self.observed_at.tzinfo is None or self.observed_at.utcoffset() is None:
                raise ValueError("observed_at must be timezone-aware")
            if self.observed_at > self.retrieved_at:
                raise ValueError("observed_at cannot be later than retrieved_at")


@dataclass(frozen=True)
class NFLSignal:
    event_id: str
    kind: EventKind
    player_name: str
    team: str
    occurred_at: datetime
    evidence_ids: tuple[str, ...]

    def __post_init__(self) -> None:
        if not self.event_id.strip() or not self.player_name.strip() or not self.team.strip():
            raise ValueError("event_id, player_name, and team are required")
        if self.occurred_at.tzinfo is None or self.occurred_at.utcoffset() is None:
            raise ValueError("occurred_at must be timezone-aware")
        if not self.evidence_ids:
            raise ValueError("each NFL signal must reference at least one evidence record")


@dataclass(frozen=True)
class ImpactLink:
    event_id: str
    beneficiary_name: str
    beneficiary_team: str
    relationship: str
    rationale: str
    evidence_ids: tuple[str, ...]

    def __post_init__(self) -> None:
        if not all((self.event_id.strip(), self.beneficiary_name.strip(),
                    self.beneficiary_team.strip(), self.relationship.strip(),
                    self.rationale.strip())):
            raise ValueError("impact-link identity and rationale fields are required")


@dataclass(frozen=True)
class OpportunityCandidate:
    trigger_event_id: str
    trigger_kind: EventKind
    player_name: str
    team: str
    relationship: str
    rationale: str
    evidence: tuple[EvidenceRecord, ...]
    conclusion_status: EvidenceStatus = EvidenceStatus.INFERRED

    @property
    def evidence_strength(self) -> str:
        """A qualitative evidence-coverage label, not a probability or projection."""
        verified = sum(item.status is EvidenceStatus.VERIFIED for item in self.evidence)
        inferred = sum(item.status is EvidenceStatus.INFERRED for item in self.evidence)
        if verified >= 2:
            return "strong"
        if verified == 1 or inferred >= 2:
            return "moderate"
        return "limited"
