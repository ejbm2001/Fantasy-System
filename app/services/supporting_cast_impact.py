"""Evidence-gated supporting-cast impact assessment.

This module measures dependency risk; it deliberately does not invent fantasy-point
adjustments. Point deltas require position/role-specific calibration against the
D.N.A. Prediction Ledger before they may affect a projection.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
from typing import Iterable


class Availability(str, Enum):
    OUT = "out"
    DOUBTFUL = "doubtful"
    QUESTIONABLE = "questionable"
    PROBABLE = "probable"
    ACTIVE = "active"
    NOT_REPORTED = "not_reported"
    UNKNOWN = "unknown"


class EvidenceState(str, Enum):
    VERIFIED = "verified"
    INFERRED = "inferred"
    NOT_REPORTED = "not_reported"
    CONFLICTED = "conflicted"


@dataclass(frozen=True)
class TeammateEvidence:
    player_id: str
    position: str
    availability: Availability
    evidence_state: EvidenceState
    retrieved_at: datetime
    source: str
    dependency_weight: float
    replacement_quality: float


@dataclass(frozen=True)
class SupportingCastAssessment:
    risk_score: float
    risk_band: str
    verified_inputs: int
    inferred_inputs: int
    unknown_inputs: int
    stale_inputs: int
    explanation: tuple[str, ...]
    projection_adjustment_points: None = None


_STATUS_SEVERITY = {
    Availability.OUT: 1.0,
    Availability.DOUBTFUL: 0.75,
    Availability.QUESTIONABLE: 0.45,
    Availability.PROBABLE: 0.20,
    Availability.ACTIVE: 0.0,
}
_MAX_EVIDENCE_AGE_HOURS = 36


def assess_supporting_cast(
    evidence: Iterable[TeammateEvidence],
    *,
    as_of: datetime,
    max_age_hours: int = _MAX_EVIDENCE_AGE_HOURS,
) -> SupportingCastAssessment:
    """Return a bounded dependency-risk score using only explicit evidence.

    Each teammate contribution is dependency_weight * (1 - replacement_quality)
    * availability_severity. Weights are normalized by the sum of dependency
    weights for verified, fresh records. Missing/conflicted/stale evidence is
    counted and explained, never silently treated as healthy.
    """
    if as_of.tzinfo is None or as_of.utcoffset() is None:
        raise ValueError("as_of must be timezone-aware")
    if max_age_hours < 0:
        raise ValueError("max_age_hours cannot be negative")

    rows = tuple(evidence)
    seen: set[str] = set()
    weighted_impact = 0.0
    total_weight = 0.0
    verified = inferred = unknown = stale = 0
    notes: list[str] = []

    for item in rows:
        if not item.player_id or item.player_id in seen:
            raise ValueError("supporting-cast player IDs must be non-empty and unique")
        seen.add(item.player_id)
        if not item.source.strip():
            raise ValueError("each evidence record must identify its source")
        if item.retrieved_at.tzinfo is None or item.retrieved_at.utcoffset() is None:
            raise ValueError("retrieved_at must be timezone-aware")
        if not 0.0 <= item.dependency_weight <= 1.0:
            raise ValueError("dependency_weight must be between 0 and 1")
        if not 0.0 <= item.replacement_quality <= 1.0:
            raise ValueError("replacement_quality must be between 0 and 1")

        age_hours = (as_of - item.retrieved_at).total_seconds() / 3600
        if age_hours < 0:
            unknown += 1
            notes.append(f"{item.player_id}: future-dated evidence excluded")
            continue
        if age_hours > max_age_hours:
            stale += 1
            notes.append(f"{item.player_id}: stale evidence excluded ({age_hours:.1f}h)")
            continue
        if item.evidence_state == EvidenceState.CONFLICTED:
            unknown += 1
            notes.append(f"{item.player_id}: conflicting availability evidence excluded")
            continue
        if item.evidence_state == EvidenceState.NOT_REPORTED or item.availability in {
            Availability.NOT_REPORTED, Availability.UNKNOWN
        }:
            unknown += 1
            notes.append(f"{item.player_id}: availability not established")
            continue
        if item.evidence_state == EvidenceState.INFERRED:
            inferred += 1
            notes.append(f"{item.player_id}: inferred status not scored")
            continue
        if item.evidence_state != EvidenceState.VERIFIED:
            unknown += 1
            notes.append(f"{item.player_id}: unsupported evidence state excluded")
            continue

        verified += 1
        total_weight += item.dependency_weight
        severity = _STATUS_SEVERITY[item.availability]
        contribution = (
            item.dependency_weight
            * (1.0 - item.replacement_quality)
            * severity
        )
        weighted_impact += contribution
        notes.append(
            f"{item.player_id} ({item.position}): {item.availability.value}; "
            f"dependency={item.dependency_weight:.2f}, "
            f"replacement_quality={item.replacement_quality:.2f}"
        )

    score = weighted_impact / total_weight if total_weight else 0.0
    score = min(1.0, max(0.0, score))
    band = "high" if score >= 0.60 else "moderate" if score >= 0.25 else "low"
    if unknown or stale or inferred:
        notes.append("Coverage is incomplete; risk score may understate total uncertainty.")
    return SupportingCastAssessment(
        risk_score=round(score, 4),
        risk_band=band,
        verified_inputs=verified,
        inferred_inputs=inferred,
        unknown_inputs=unknown,
        stale_inputs=stale,
        explanation=tuple(notes),
    )
