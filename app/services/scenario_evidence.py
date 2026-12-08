"""Load typed scenario evidence only from current, authorized persisted claims."""

import json
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import EvidenceRow, SourceRegistryRow
from app.services.decision_gate import (
    REQUIRED_OPPONENT_TEAM_CATEGORIES,
    REQUIRED_SCENARIO_PLAYER_CATEGORIES,
    GateStatus,
    evaluate_decision_safety,
    evaluate_persisted_player_evidence,
    evaluate_persisted_team_evidence,
)
from app.services.integrity_firewall import (
    EvidenceCategory,
    EvidenceRecord,
    EvidenceState,
    evidence_is_current,
)
from app.services.scenario_engine import (
    AvailabilityEvidence,
    CandidateEvidence,
    OpponentWeaknessEvidence,
    PlayerUsageEvidence,
)


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _load_typed_record(
    session: Session,
    *,
    entity_type: str,
    entity_id: str,
    category: EvidenceCategory,
    model,
    now: datetime,
):
    rows = session.scalars(
        select(EvidenceRow).where(
            EvidenceRow.entity_type == entity_type,
            EvidenceRow.entity_id == entity_id,
            EvidenceRow.category == category.value,
        )
    ).all()
    source_rows = session.scalars(
        select(SourceRegistryRow).where(
            SourceRegistryRow.provider_key.in_({row.provider.strip().lower() for row in rows})
        )
    ).all()
    enabled_sources = {row.provider_key: row for row in source_rows if row.enabled}
    records = []
    authorized_rows = []
    for row in rows:
        source = enabled_sources.get(row.provider.strip().lower())
        authorized = source is not None and category.value in source.supported_categories
        retrieved_at = _as_utc(row.retrieved_at)
        record = EvidenceRecord(
            entity_type=row.entity_type,
            entity_id=row.entity_id,
            category=category,
            value=row.value,
            provider=row.provider,
            provider_record_id=row.provider_record_id,
            state=row.state if authorized else EvidenceState.UNKNOWN,
            retrieved_at=retrieved_at,
            source_url=row.source_url,
            payload_sha256=row.payload_sha256,
        )
        records.append(record)
        if (
            authorized
            and row.state == EvidenceState.VERIFIED.value
            and evidence_is_current(record, now=now)
        ):
            authorized_rows.append(row)

    gate = evaluate_decision_safety(
        records,
        entity_type=entity_type,
        entity_id=entity_id,
        required_categories={category},
        now=now,
    )
    if gate.status == GateStatus.BLOCK:
        raise ValueError("; ".join(gate.reasons))
    if not authorized_rows:
        raise ValueError(f"{category.value} evidence is not verified and authorized")

    selected = max(authorized_rows, key=lambda row: _as_utc(row.retrieved_at))
    try:
        metrics = json.loads(selected.value)
    except json.JSONDecodeError as exc:
        raise ValueError(f"{category.value} evidence is not valid structured JSON") from exc
    if not isinstance(metrics, dict):
        raise ValueError(f"{category.value} evidence must be a JSON object")

    identity_field = "team" if entity_type == "team" else "player_id"
    return model.model_validate(
        {
            **metrics,
            identity_field: entity_id,
            "source": selected.provider,
            "source_record_id": selected.provider_record_id,
            "retrieved_at": _as_utc(selected.retrieved_at),
        }
    )


def load_verified_opponent_team(
    session: Session,
    *,
    player_id: str,
    now: datetime | None = None,
) -> str:
    """Resolve a player's opponent only from current, authorized schedule evidence."""
    player_id = player_id.strip()
    if not player_id:
        raise ValueError("player_id must not be blank")
    checked_at = now or datetime.now(UTC)
    if checked_at.tzinfo is None or checked_at.utcoffset() is None:
        raise ValueError("now must include a timezone")
    checked_at = checked_at.astimezone(UTC)
    rows = session.scalars(
        select(EvidenceRow).where(
            EvidenceRow.entity_type == "player",
            EvidenceRow.entity_id == player_id,
            EvidenceRow.category == EvidenceCategory.OPPONENT.value,
        )
    ).all()
    source_rows = session.scalars(
        select(SourceRegistryRow).where(
            SourceRegistryRow.provider_key.in_({row.provider.strip().lower() for row in rows})
        )
    ).all()
    enabled_sources = {row.provider_key: row for row in source_rows if row.enabled}
    records = []
    current_rows = []
    for row in rows:
        source = enabled_sources.get(row.provider.strip().lower())
        authorized = (
            source is not None
            and EvidenceCategory.OPPONENT.value in source.supported_categories
        )
        record = EvidenceRecord(
            entity_type="player",
            entity_id=player_id,
            category=EvidenceCategory.OPPONENT,
            value=row.value,
            provider=row.provider,
            provider_record_id=row.provider_record_id,
            state=row.state if authorized else EvidenceState.UNKNOWN,
            retrieved_at=_as_utc(row.retrieved_at),
            source_url=row.source_url,
            payload_sha256=row.payload_sha256,
        )
        records.append(record)
        if (
            authorized
            and row.state == EvidenceState.VERIFIED.value
            and evidence_is_current(record, now=checked_at)
        ):
            current_rows.append(row)

    gate = evaluate_decision_safety(
        records,
        entity_type="player",
        entity_id=player_id,
        required_categories={EvidenceCategory.OPPONENT},
        now=checked_at,
    )
    if gate.status == GateStatus.BLOCK:
        raise ValueError("; ".join(gate.reasons))
    if not current_rows:
        raise ValueError("verified opponent schedule evidence is unavailable")
    opponents = {row.value.strip().upper() for row in current_rows}
    if len(opponents) != 1:
        raise ValueError("conflicting opponent schedule evidence")
    return next(iter(opponents))


def load_candidate_evidence_for_player(
    session: Session,
    *,
    player_id: str,
    now: datetime | None = None,
) -> CandidateEvidence:
    """Load a candidate and resolve its opponent from verified persisted schedule evidence."""
    opponent_team = load_verified_opponent_team(session, player_id=player_id, now=now)
    return load_candidate_evidence(
        session,
        player_id=player_id,
        opponent_team=opponent_team,
        now=now,
    )


def load_candidate_evidence(
    session: Session,
    *,
    player_id: str,
    opponent_team: str,
    now: datetime | None = None,
) -> CandidateEvidence:
    """Build one candidate bundle from verified persisted player and opponent evidence."""
    player_id = player_id.strip()
    if not player_id:
        raise ValueError("player_id must not be blank")
    checked_at = now or datetime.now(UTC)
    if checked_at.tzinfo is None or checked_at.utcoffset() is None:
        raise ValueError("now must include a timezone")
    checked_at = checked_at.astimezone(UTC)
    normalized_team = opponent_team.strip().upper()
    persisted_opponent = load_verified_opponent_team(
        session, player_id=player_id, now=checked_at
    )
    if persisted_opponent != normalized_team:
        raise ValueError("opponent team does not match verified persisted schedule evidence")

    player_gate = evaluate_persisted_player_evidence(
        session,
        [player_id],
        now=checked_at,
        required_categories=REQUIRED_SCENARIO_PLAYER_CATEGORIES,
    )[player_id]
    if player_gate.status == GateStatus.BLOCK:
        raise ValueError("; ".join(player_gate.reasons))

    team_gate = evaluate_persisted_team_evidence(
        session,
        [normalized_team],
        now=checked_at,
        required_categories=REQUIRED_OPPONENT_TEAM_CATEGORIES,
    )[normalized_team]
    if team_gate.status == GateStatus.BLOCK:
        raise ValueError("; ".join(team_gate.reasons))

    usage = _load_typed_record(
        session,
        entity_type="player",
        entity_id=player_id,
        category=EvidenceCategory.PLAYER_USAGE,
        model=PlayerUsageEvidence,
        now=checked_at,
    )
    availability = _load_typed_record(
        session,
        entity_type="player",
        entity_id=player_id,
        category=EvidenceCategory.AVAILABILITY,
        model=AvailabilityEvidence,
        now=checked_at,
    )
    opponent = _load_typed_record(
        session,
        entity_type="team",
        entity_id=normalized_team,
        category=EvidenceCategory.OPPONENT_DEFENSE,
        model=OpponentWeaknessEvidence,
        now=checked_at,
    )
    return CandidateEvidence(
        player_id=player_id,
        opponent_team=normalized_team,
        usage=usage,
        opponent=opponent,
        availability=availability,
    )
