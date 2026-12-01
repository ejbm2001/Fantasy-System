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


def evaluate_decision_safety(
    evidence: list[EvidenceRecord],
    *,
    required_categories: set[EvidenceCategory],
    now: datetime | None = None,
) -> GateResult:
    """Allow only when each required category has one current, verified, conflict-free claim."""
    checked_at = now or datetime.now(UTC)
    reasons: list[str] = []
    for category in sorted(required_categories, key=lambda item: item.value):
        claims = [item for item in evidence if item.category == category]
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
    )
