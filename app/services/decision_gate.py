"""Fail-closed gate for recommendations that depend on critical evidence."""

from datetime import UTC, datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import EvidenceRow
from app.services.source_governance import evaluate_source_eligibility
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


REQUIRED_PLAYER_DECISION_CATEGORIES = {
    EvidenceCategory.PLAYER_IDENTITY,
    EvidenceCategory.TEAM_ASSIGNMENT,
    EvidenceCategory.INJURY,
    EvidenceCategory.GAME_STATUS,
    EvidenceCategory.TRANSACTION,
    EvidenceCategory.DEPTH_CHART,
    EvidenceCategory.PROJECTION,
}
REQUIRED_SCENARIO_PLAYER_CATEGORIES = {
    EvidenceCategory.PLAYER_USAGE,
    EvidenceCategory.AVAILABILITY,
    EvidenceCategory.OPPONENT,
}
REQUIRED_OPPONENT_TEAM_CATEGORIES = {EvidenceCategory.OPPONENT_DEFENSE}


def evaluate_persisted_player_evidence(
    session: Session,
    player_ids: list[str],
    *,
    now: datetime | None = None,
    required_categories: set[EvidenceCategory] | None = None,
) -> dict[str, GateResult]:
    """Evaluate persisted sourced evidence for each canonical player, failing closed.

    Evidence is read by exact canonical identity. Records for another player can
    never satisfy this player's required categories.
    """
    normalized_ids = sorted({player_id.strip() for player_id in player_ids if player_id.strip()})
    if not normalized_ids or len(normalized_ids) != len(player_ids):
        raise ValueError("one or more valid canonical player IDs are required")
    rows = session.scalars(
        select(EvidenceRow).where(
            EvidenceRow.entity_type == "player",
            EvidenceRow.entity_id.in_(normalized_ids),
        )
    ).all()
    source_rows = session.scalars(
        select(SourceRegistryRow).where(
            SourceRegistryRow.provider_key.in_({row.provider.strip().lower() for row in rows})
        )
    ).all()
    records = []
    policy_rejections: dict[str, list[str]] = {}
    checked_at = now or datetime.now(UTC)
    for row in rows:
        eligibility = evaluate_source_eligibility(
            session,
            provider_key=row.provider,
            category=row.category,
            entity_type=row.entity_type,
            observed_at=row.observed_at,
            retrieved_at=row.retrieved_at,
            now=checked_at,
        )
        source_is_authorized = eligibility.eligible
        if not source_is_authorized:
            policy_rejections.setdefault(row.entity_id, []).append(
                f"{row.category}: {eligibility.reason}"
            )
        retrieved_at = row.retrieved_at
        if retrieved_at.tzinfo is None or retrieved_at.utcoffset() is None:
            retrieved_at = retrieved_at.replace(tzinfo=UTC)
        records.append(
            EvidenceRecord(
                entity_type=row.entity_type,
                entity_id=row.entity_id,
                category=row.category,
                value=row.value,
                provider=row.provider,
                provider_record_id=row.provider_record_id,
                state=row.state if source_is_authorized else EvidenceState.UNKNOWN,
                retrieved_at=retrieved_at,
                source_url=row.source_url,
                payload_sha256=row.payload_sha256,
            )
        )
    categories = required_categories or REQUIRED_PLAYER_DECISION_CATEGORIES
    results = {}
    for player_id in normalized_ids:
        result = evaluate_decision_safety(
            records,
            entity_type="player",
            entity_id=player_id,
            required_categories=categories,
            now=now,
        )
        if policy_rejections.get(player_id):
            result = result.model_copy(
                update={"status": GateStatus.BLOCK,
                        "reasons": result.reasons + sorted(set(policy_rejections[player_id]))}
            )
        results[player_id] = result
    return results


def evaluate_persisted_team_evidence(
    session: Session,
    team_codes: list[str],
    *,
    now: datetime | None = None,
    required_categories: set[EvidenceCategory] | None = None,
) -> dict[str, GateResult]:
    """Evaluate current, authorized evidence for each opponent team independently."""
    normalized_codes = sorted({team.strip().upper() for team in team_codes if team.strip()})
    if not normalized_codes or len(normalized_codes) != len(team_codes):
        raise ValueError("one or more valid NFL team codes are required")
    rows = session.scalars(
        select(EvidenceRow).where(
            EvidenceRow.entity_type == "team",
            EvidenceRow.entity_id.in_(normalized_codes),
        )
    ).all()
    source_rows = session.scalars(
        select(SourceRegistryRow).where(
            SourceRegistryRow.provider_key.in_({row.provider.strip().lower() for row in rows})
        )
    ).all()
    records = []
    policy_rejections: dict[str, list[str]] = {}
    checked_at = now or datetime.now(UTC)
    for row in rows:
        eligibility = evaluate_source_eligibility(
            session,
            provider_key=row.provider,
            category=row.category,
            entity_type=row.entity_type,
            observed_at=row.observed_at,
            retrieved_at=row.retrieved_at,
            now=checked_at,
        )
        source_is_authorized = eligibility.eligible
        if not source_is_authorized:
            policy_rejections.setdefault(row.entity_id, []).append(
                f"{row.category}: {eligibility.reason}"
            )
        retrieved_at = row.retrieved_at
        if retrieved_at.tzinfo is None or retrieved_at.utcoffset() is None:
            retrieved_at = retrieved_at.replace(tzinfo=UTC)
        records.append(
            EvidenceRecord(
                entity_type=row.entity_type,
                entity_id=row.entity_id,
                category=row.category,
                value=row.value,
                provider=row.provider,
                provider_record_id=row.provider_record_id,
                state=row.state if source_is_authorized else EvidenceState.UNKNOWN,
                retrieved_at=retrieved_at,
                source_url=row.source_url,
                payload_sha256=row.payload_sha256,
            )
        )
    categories = required_categories or REQUIRED_OPPONENT_TEAM_CATEGORIES
    results = {}
    for team_code in normalized_codes:
        result = evaluate_decision_safety(
            records,
            entity_type="team",
            entity_id=team_code,
            required_categories=categories,
            now=now,
        )
        if policy_rejections.get(team_code):
            result = result.model_copy(
                update={"status": GateStatus.BLOCK,
                        "reasons": result.reasons + sorted(set(policy_rejections[team_code]))}
            )
        results[team_code] = result
    return results
