"""Evidence-gated NFL event assessments and opportunity prioritization.

This layer organizes existing normalized signals and impact candidates. It does
not assign fantasy projections or calibrated probabilities.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from collections.abc import Iterable, Mapping

from .data_ingestion import IngestionConflict
from .models import (
    EvidenceRecord, EvidenceStatus, NFLSignal, OpportunityCandidate,
)


@dataclass(frozen=True)
class EventAssessment:
    event_id: str
    status: EvidenceStatus
    evidence_count: int
    latest_retrieval_at: datetime
    conflicted: bool
    reasons: tuple[str, ...]
    actionable_for_candidate_generation: bool


@dataclass(frozen=True)
class PrioritizedOpportunity:
    candidate: OpportunityCandidate
    priority_tier: str
    evidence_recency_hours: float
    review_required: bool
    review_reasons: tuple[str, ...]


def assess_events(
    signals: Iterable[NFLSignal],
    evidence_by_id: Mapping[str, EvidenceRecord],
    conflicts: Iterable[IngestionConflict] = (),
    *,
    now: datetime,
    max_age: timedelta = timedelta(hours=24),
) -> tuple[EventAssessment, ...]:
    """Resolve event evidence conservatively; conflict/staleness blocks promotion."""
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must be timezone-aware")
    if max_age.total_seconds() < 0:
        raise ValueError("max_age cannot be negative")
    now = now.astimezone(timezone.utc)
    conflicted_ids = {
        evidence_id for conflict in conflicts for evidence_id in conflict.evidence_ids
    }
    results = []
    for signal in signals:
        missing = [key for key in signal.evidence_ids if key not in evidence_by_id]
        if missing:
            raise ValueError(
                f"missing evidence for {signal.event_id}: {', '.join(missing)}"
            )
        records = [evidence_by_id[key] for key in signal.evidence_ids]
        latest = max(item.retrieved_at.astimezone(timezone.utc) for item in records)
        stale = any(now - item.retrieved_at.astimezone(timezone.utc) > max_age
                    for item in records)
        conflict = any(item.evidence_id in conflicted_ids for item in records)
        statuses = {item.status for item in records}
        reasons = []
        if conflict:
            reasons.append("conflicting source statements")
        if stale or EvidenceStatus.UNKNOWN in statuses:
            reasons.append("stale or unknown evidence")
        if conflict or stale or EvidenceStatus.UNKNOWN in statuses:
            status = EvidenceStatus.UNKNOWN
        elif EvidenceStatus.VERIFIED in statuses:
            status = EvidenceStatus.VERIFIED
        else:
            status = EvidenceStatus.INFERRED
        results.append(EventAssessment(
            event_id=signal.event_id,
            status=status,
            evidence_count=len(records),
            latest_retrieval_at=latest,
            conflicted=conflict,
            reasons=tuple(reasons),
            actionable_for_candidate_generation=status is not EvidenceStatus.UNKNOWN,
        ))
    return tuple(results)


def prioritize_opportunities(
    candidates: Iterable[OpportunityCandidate],
    *,
    now: datetime,
    max_age: timedelta = timedelta(hours=24),
    conflicts: Iterable[IngestionConflict] = (),
) -> tuple[PrioritizedOpportunity, ...]:
    """Rank candidates for human review, never as start/sit recommendations.

    A conflict or stale/unknown evidence forces the lowest tier. Otherwise
    evidence recency and verified coverage determine a qualitative tier.
    """
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must be timezone-aware")
    if max_age.total_seconds() < 0:
        raise ValueError("max_age cannot be negative")
    now = now.astimezone(timezone.utc)
    conflicted = {key for item in conflicts for key in item.evidence_ids}
    output = []
    for candidate in candidates:
        if not candidate.evidence:
            raise ValueError("candidate must contain evidence")
        latest = max(item.retrieved_at.astimezone(timezone.utc)
                     for item in candidate.evidence)
        age = max(0.0, (now - latest).total_seconds() / 3600)
        stale = any(now - item.retrieved_at.astimezone(timezone.utc) > max_age
                    for item in candidate.evidence)
        conflict = any(item.evidence_id in conflicted for item in candidate.evidence)
        unknown = any(item.status is EvidenceStatus.UNKNOWN for item in candidate.evidence)
        verified = sum(item.status is EvidenceStatus.VERIFIED for item in candidate.evidence)
        review_reasons = []
        if conflict:
            review_reasons.append("conflicting evidence")
        if stale:
            review_reasons.append("stale evidence")
        if unknown:
            review_reasons.append("unknown evidence")
        if conflict or stale or unknown:
            tier = "hold"
        elif verified >= 2:
            tier = "priority_review"
        elif verified == 1:
            tier = "standard_review"
        else:
            tier = "exploratory"
        output.append(PrioritizedOpportunity(
            candidate=candidate,
            priority_tier=tier,
            evidence_recency_hours=round(age, 2),
            review_required=bool(review_reasons) or tier != "priority_review",
            review_reasons=tuple(review_reasons),
        ))
    order = {"priority_review": 0, "standard_review": 1, "exploratory": 2, "hold": 3}
    return tuple(sorted(output, key=lambda item: (
        order[item.priority_tier], item.evidence_recency_hours,
        item.candidate.player_name.casefold(),
    )))
