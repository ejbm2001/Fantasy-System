"""Guarded, provider-neutral ingestion for NFL transaction and availability evidence.

A source must be explicitly enabled and declare support for the requested category.
This module normalizes and persists claims; it does not independently authenticate a
provider's truthfulness or fetch data from an external API.
"""

from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation

from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.models import EvidenceRow, NFLPlayerRow, SourceRegistryRow
from app.db.repositories import store_conflict, store_evidence
from app.services.integrity_firewall import (
    DEFAULT_FRESHNESS,
    AvailabilityState,
    EvidenceCategory,
    EvidenceConflict,
    EvidenceRecord,
    EvidenceState,
    TransactionState,
)


class NFLClaim(BaseModel):
    model_config = ConfigDict(extra="forbid")

    canonical_player_id: str = Field(min_length=1, max_length=160)
    category: EvidenceCategory
    value: str = Field(min_length=1, max_length=1000)
    provider_record_id: str = Field(min_length=1, max_length=160)
    state: EvidenceState = EvidenceState.INFERRED
    retrieved_at: datetime
    source_url: str | None = Field(default=None, max_length=500)
    payload_sha256: str | None = Field(default=None, pattern=r"^[a-fA-F0-9]{64}$")

    @field_validator("canonical_player_id", "value", "provider_record_id")
    @classmethod
    def strip_required(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("claim identifiers and value must not be blank")
        return value

    @field_validator("retrieved_at")
    @classmethod
    def require_aware_timestamp(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("retrieved_at must include a timezone")
        return value.astimezone(UTC)


_SUPPORTED_PLAYER_CATEGORIES = {
    EvidenceCategory.PLAYER_IDENTITY,
    EvidenceCategory.TEAM_ASSIGNMENT,
    EvidenceCategory.INJURY,
    EvidenceCategory.GAME_STATUS,
    EvidenceCategory.TRANSACTION,
    EvidenceCategory.DEPTH_CHART,
    EvidenceCategory.PROJECTION,
}
_NFL_TEAM_CODES = {
    "ARI",
    "ATL",
    "BAL",
    "BUF",
    "CAR",
    "CHI",
    "CIN",
    "CLE",
    "DAL",
    "DEN",
    "DET",
    "GB",
    "HOU",
    "IND",
    "JAX",
    "KC",
    "LAC",
    "LAR",
    "LV",
    "MIA",
    "MIN",
    "NE",
    "NO",
    "NYG",
    "NYJ",
    "PHI",
    "PIT",
    "SEA",
    "SF",
    "TB",
    "TEN",
    "WAS",
}
_DEPTH_CHART_ROLES = {"starter", "backup", "third_string", "rotational", "practice_squad"}


def _normalize_claim_value(category: EvidenceCategory, value: str, *, player_name: str) -> str:
    normalized = value.strip().lower().replace(" ", "_")
    if category == EvidenceCategory.PLAYER_IDENTITY:
        if normalized.replace("_", " ") != player_name.strip().lower():
            raise ValueError("player identity claim does not match the canonical player")
        return player_name.strip()
    if category == EvidenceCategory.TEAM_ASSIGNMENT:
        team = value.strip().upper()
        if team not in _NFL_TEAM_CODES:
            raise ValueError("team assignment must use a recognized NFL team code")
        return team
    if category in {EvidenceCategory.INJURY, EvidenceCategory.GAME_STATUS}:
        non_confirming_states = {
            EvidenceState.NOT_REPORTED.value,
            EvidenceState.NOT_DECLARED_INACTIVE.value,
        }
        if normalized in non_confirming_states:
            return normalized
        return AvailabilityState(normalized).value
    if category == EvidenceCategory.TRANSACTION:
        if normalized in {item.value for item in TransactionState}:
            return TransactionState(normalized).value
        parts = normalized.split(":")
        if (
            len(parts) == 3
            and parts[0] == TransactionState.COMPLETED.value
            and parts[1]
            in {
                "released",
                "waived",
                "signed",
                "promoted",
                "elevated",
                "demoted",
                "traded",
            }
            and (parts[2] == "none" or parts[2].upper() in _NFL_TEAM_CODES)
        ):
            return f"completed:{parts[1]}:{parts[2].upper()}"
        raise ValueError("transaction evidence must be a recognized completed transaction")
    if category == EvidenceCategory.DEPTH_CHART:
        if normalized not in _DEPTH_CHART_ROLES:
            raise ValueError("depth chart value must be a recognized role")
        return normalized
    if category == EvidenceCategory.PROJECTION:
        try:
            projection = Decimal(value.strip())
        except InvalidOperation as exc:
            raise ValueError("projection evidence must be numeric") from exc
        if not projection.is_finite() or projection < 0:
            raise ValueError("projection evidence must be finite and non-negative")
        return str(projection.normalize())
    raise ValueError("unsupported player evidence category")


def ingest_nfl_claim(
    session: Session,
    *,
    source_key: str,
    claim: NFLClaim,
    now: datetime | None = None,
) -> EvidenceRow:
    """Persist a claim only from an enabled, category-authorized source and known player."""
    current = now or datetime.now(UTC)
    if current.tzinfo is None or current.utcoffset() is None:
        raise ValueError("now must include a timezone")
    current = current.astimezone(UTC)
    source = session.scalar(
        select(SourceRegistryRow).where(
            SourceRegistryRow.provider_key == source_key.strip().lower()
        )
    )
    if source is None or not source.enabled:
        raise PermissionError("evidence source is not enabled")
    if claim.category.value not in source.supported_categories:
        raise PermissionError("source is not authorized for this evidence category")
    if claim.category not in _SUPPORTED_PLAYER_CATEGORIES:
        raise ValueError("unsupported NFL player evidence category")
    if claim.retrieved_at > current:
        raise ValueError("claim timestamp cannot be in the future")
    max_age = DEFAULT_FRESHNESS.get(claim.category)
    if max_age is None or current - claim.retrieved_at > max_age:
        raise ValueError("claim is stale and cannot enter the current evidence stream")
    player = session.get(NFLPlayerRow, claim.canonical_player_id)
    if player is None:
        raise ValueError("claim references an unknown canonical NFL player")
    normalized_value = _normalize_claim_value(
        claim.category, claim.value, player_name=player.full_name
    )
    record = EvidenceRecord(
        entity_type="player",
        entity_id=claim.canonical_player_id,
        category=claim.category,
        value=normalized_value,
        provider=source.provider_key,
        provider_record_id=claim.provider_record_id,
        state=claim.state,
        retrieved_at=claim.retrieved_at,
        source_url=claim.source_url,
        payload_sha256=claim.payload_sha256,
    )

    # The database unique index closes the race left by the fast-path lookup.
    existing = session.scalar(
        select(EvidenceRow).where(
            EvidenceRow.provider == record.provider,
            EvidenceRow.provider_record_id == record.provider_record_id,
            EvidenceRow.entity_type == record.entity_type,
            EvidenceRow.entity_id == record.entity_id,
            EvidenceRow.category == record.category.value,
        )
    )

    def verify_replay(row: EvidenceRow) -> EvidenceRow:
        timestamp = row.retrieved_at
        if timestamp.tzinfo is None:
            timestamp = timestamp.replace(tzinfo=UTC)
        same_payload = (
            row.value == record.value
            and row.state == record.state.value
            and timestamp.astimezone(UTC) == record.retrieved_at.astimezone(UTC)
            and row.source_url == record.source_url
            and row.payload_sha256 == record.payload_sha256
        )
        if not same_payload:
            raise ValueError(
                "provider record ID was reused with different claim content; manual review required"
            )
        return row

    if existing is not None:
        return verify_replay(existing)

    # A savepoint lets a concurrent unique-key loser recover without poisoning
    # the caller's outer transaction.
    try:
        with session.begin_nested():
            stored = store_evidence(session, record)
    except IntegrityError:
        winner = session.scalar(
            select(EvidenceRow).where(
                EvidenceRow.provider == record.provider,
                EvidenceRow.provider_record_id == record.provider_record_id,
                EvidenceRow.entity_type == record.entity_type,
                EvidenceRow.entity_id == record.entity_id,
                EvidenceRow.category == record.category.value,
            )
        )
        if winner is None:
            raise
        return verify_replay(winner)
    cutoff = current - max_age
    prior = session.scalars(
        select(EvidenceRow).where(
            EvidenceRow.entity_type == "player",
            EvidenceRow.entity_id == claim.canonical_player_id,
            EvidenceRow.category == claim.category.value,
            EvidenceRow.state == EvidenceState.VERIFIED.value,
            EvidenceRow.retrieved_at >= cutoff,
        )
    ).all()
    if record.state == EvidenceState.VERIFIED:
        disagreements = [row for row in prior if row.value != record.value]
        if disagreements:
            store_conflict(
                session,
                EvidenceConflict(
                    entity_type="player",
                    entity_id=claim.canonical_player_id,
                    category=claim.category,
                    values=sorted({record.value, *(row.value for row in disagreements)}),
                    providers=sorted({record.provider, *(row.provider for row in disagreements)}),
                    detected_at=current,
                ),
            )
    return stored
