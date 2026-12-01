"""Guarded, provider-neutral ingestion for NFL transaction and availability evidence.

A source must be explicitly enabled and declare support for the requested category.
This module normalizes and persists claims; it does not independently authenticate a
provider's truthfulness or fetch data from an external API.
"""
from datetime import UTC, datetime, timedelta

from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import EvidenceRow, NFLPlayerRow, SourceRegistryRow
from app.db.repositories import store_conflict, store_evidence
from app.services.integrity_firewall import (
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


_CATEGORY_MAX_AGE = {
    EvidenceCategory.INJURY: timedelta(hours=4),
    EvidenceCategory.TRANSACTION: timedelta(hours=6),
}


def _normalize_claim_value(category: EvidenceCategory, value: str) -> str:
    normalized = value.strip().lower().replace(" ", "_")
    if category == EvidenceCategory.INJURY:
        return AvailabilityState(normalized).value
    if category == EvidenceCategory.TRANSACTION:
        return TransactionState(normalized).value
    raise ValueError("NFL ingestion currently accepts injury and transaction claims only")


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
        select(SourceRegistryRow).where(SourceRegistryRow.provider_key == source_key.strip().lower())
    )
    if source is None or not source.enabled:
        raise PermissionError("evidence source is not enabled")
    if claim.category.value not in source.supported_categories:
        raise PermissionError("source is not authorized for this evidence category")
    if claim.category not in _CATEGORY_MAX_AGE:
        raise ValueError("unsupported NFL evidence category")
    if claim.retrieved_at > current:
        raise ValueError("claim timestamp cannot be in the future")
    if current - claim.retrieved_at > _CATEGORY_MAX_AGE[claim.category]:
        raise ValueError("claim is stale and cannot enter the current evidence stream")
    player = session.get(NFLPlayerRow, claim.canonical_player_id)
    if player is None:
        raise ValueError("claim references an unknown canonical NFL player")
    normalized_value = _normalize_claim_value(claim.category, claim.value)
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

    # Provider record IDs are idempotency keys within a canonical entity/category.
    # Replays are safe; a changed payload under the same key is rejected for review.
    existing = session.scalar(
        select(EvidenceRow).where(
            EvidenceRow.provider == record.provider,
            EvidenceRow.provider_record_id == record.provider_record_id,
            EvidenceRow.entity_type == record.entity_type,
            EvidenceRow.entity_id == record.entity_id,
            EvidenceRow.category == record.category.value,
        )
    )
    if existing is not None:
        existing_retrieved_at = existing.retrieved_at
        if existing_retrieved_at.tzinfo is None:
            # SQLite drops timezone metadata for DateTime(timezone=True); values are stored in UTC.
            existing_retrieved_at = existing_retrieved_at.replace(tzinfo=UTC)
        same_payload = (
            existing.value == record.value
            and existing.state == record.state.value
            and existing_retrieved_at.astimezone(UTC) == record.retrieved_at.astimezone(UTC)
            and existing.source_url == record.source_url
            and existing.payload_sha256 == record.payload_sha256
        )
        if not same_payload:
            raise ValueError(
                "provider record ID was reused with different claim content; manual review required"
            )
        return existing

    cutoff = current - _CATEGORY_MAX_AGE[claim.category]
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
        disagreements = [
            row for row in prior
            if row.value != record.value and row.provider != record.provider
        ]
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
    return store_evidence(session, record)
