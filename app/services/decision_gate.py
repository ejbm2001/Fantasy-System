"""Fail-closed gate for recommendations that depend on critical evidence."""

from datetime import UTC, datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict

from app.services.integrity_firewall import (
    DEFAULT_FRESHNESS,
    EvidenceCategory,
    EvidenceRecord,
    EvidenceState,
    evidence_is_current,
)


class GateStatus(StrEnum):
    ALLOW = "allow"
    BLOCK = "block"


class GateResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: GateStatus
    reasons: list[str]
    checked_at: datetime
    entity_type: str
    entity_id: str


def evaluate_decision_safety(
    evidence: list[EvidenceRecord],
    *,
    entity_type: str,
    entity_id: str,
    required_categories: set[EvidenceCategory],
    now: datetime | None = None,
) -> GateResult:
    """Evaluate one entity only; evidence about another player can never satisfy this gate."""
    normalized_type = entity_type.strip()
    normalized_id = entity_id.strip()
    if not normalized_type or not normalized_id:
        raise ValueError("target entity type and ID must not be blank")

    checked_at = now or datetime.now(UTC)
    if checked_at.tzinfo is None or checked_at.utcoffset() is None:
        raise ValueError("now must include a timezone")
    checked_at = checked_at.astimezone(UTC)

    target_evidence = [
        item
        for item in evidence
        if item.entity_type == normalized_type and item.entity_id == normalized_id
    ]
    reasons: list[str] = []
    if not required_categories:
        reasons.append("no required evidence categories configured")
    for category in sorted(required_categories, key=lambda item: item.value):
        claims = [item for item in target_evidence if item.category == category]
        verified_current = [
            item
            for item in claims
            if item.state == EvidenceState.VERIFIED
            and evidence_is_current(item, now=checked_at, policies=DEFAULT_FRESHNESS)
        ]
        if not verified_current:
            reasons.append(f"{category.value}: missing, unverified or stale evidence")
            continue
        values = {item.value for item in verified_current}
        if len(values) > 1:
            reasons.append(f"{category.value}: conflicting verified evidence")

    return GateResult(
        status=GateStatus.BLOCK if reasons else GateStatus.ALLOW,
        reasons=reasons,
        checked_at=checked_at,
        entity_type=normalized_type,
        entity_id=normalized_id,
    )
