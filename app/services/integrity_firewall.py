"""Evidence normalization, freshness policies, identity mapping and conflict detection.

This module is deliberately provider-agnostic. It does not claim that evidence is
true merely because it is well-formed; adapters must supply trustworthy sources.
"""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime, timedelta
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class EvidenceState(StrEnum):
    VERIFIED = "verified"
    INFERRED = "inferred"
    UNKNOWN = "unknown"
    NOT_REPORTED = "not_reported"
    NOT_DECLARED_INACTIVE = "not_declared_inactive"


class EvidenceCategory(StrEnum):
    PLAYER_IDENTITY = "player_identity"
    TEAM_ASSIGNMENT = "team_assignment"
    INJURY = "injury"
    GAME_STATUS = "game_status"
    TRANSACTION = "transaction"
    DEPTH_CHART = "depth_chart"
    PROJECTION = "projection"
    PLAYER_USAGE = "player_usage"
    AVAILABILITY = "availability"
    OPPONENT = "opponent"
    OPPONENT_DEFENSE = "opponent_defense"
    WEATHER = "weather"
    LEAGUE_CONFIGURATION = "league_configuration"


class AvailabilityState(StrEnum):
    ACTIVE = "active"
    INACTIVE = "inactive"
    OUT = "out"
    DOUBTFUL = "doubtful"
    QUESTIONABLE = "questionable"
    PROBABLE = "probable"
    LIMITED = "limited"
    FULL = "full"
    INJURED_RESERVE = "injured_reserve"
    UNKNOWN = "unknown"


class TransactionState(StrEnum):
    COMPLETED = "completed"
    REPORTED = "reported"
    RUMORED = "rumored"
    VOIDED = "voided"
    UNKNOWN = "unknown"


class EvidenceRecord(BaseModel):
    """A sourced claim. Values are strings to preserve provider representation."""

    model_config = ConfigDict(extra="forbid")

    entity_type: str = Field(min_length=1, max_length=40)
    entity_id: str = Field(min_length=1, max_length=160)
    category: EvidenceCategory
    value: str = Field(min_length=1, max_length=1000)
    provider: str = Field(min_length=1, max_length=80)
    provider_record_id: str = Field(min_length=1, max_length=160)
    state: EvidenceState
    retrieved_at: datetime
    observed_at: datetime | None = None
    source_url: str | None = Field(default=None, max_length=500)
    payload_sha256: str | None = Field(default=None, pattern=r"^[a-fA-F0-9]{64}$")

    @field_validator("entity_type", "entity_id", "value", "provider", "provider_record_id")
    @classmethod
    def strip_nonempty(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("value must not be blank")
        return value

    @field_validator("retrieved_at", "observed_at")
    @classmethod
    def normalize_time(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("evidence timestamps must include a timezone")
        return value.astimezone(UTC)

    @model_validator(mode="after")
    def validate_observation_chronology(self) -> "EvidenceRecord":
        if self.observed_at is not None and self.observed_at > self.retrieved_at:
            raise ValueError("observed_at cannot follow retrieved_at")
        return self


DEFAULT_FRESHNESS: dict[EvidenceCategory, timedelta] = {
    EvidenceCategory.PLAYER_IDENTITY: timedelta(days=30),
    EvidenceCategory.TEAM_ASSIGNMENT: timedelta(hours=12),
    EvidenceCategory.INJURY: timedelta(hours=4),
    EvidenceCategory.GAME_STATUS: timedelta(minutes=30),
    EvidenceCategory.TRANSACTION: timedelta(hours=6),
    EvidenceCategory.DEPTH_CHART: timedelta(hours=12),
    EvidenceCategory.PROJECTION: timedelta(hours=6),
    EvidenceCategory.PLAYER_USAGE: timedelta(hours=6),
    EvidenceCategory.AVAILABILITY: timedelta(hours=2),
    EvidenceCategory.OPPONENT: timedelta(hours=24),
    EvidenceCategory.OPPONENT_DEFENSE: timedelta(hours=12),
    EvidenceCategory.WEATHER: timedelta(hours=2),
    EvidenceCategory.LEAGUE_CONFIGURATION: timedelta(days=7),
}


def evidence_is_current(
    record: EvidenceRecord,
    *,
    now: datetime | None = None,
    policies: dict[EvidenceCategory, timedelta] | None = None,
) -> bool:
    """Check category-specific freshness; absent policy fails closed."""
    current = now or datetime.now(UTC)
    if current.tzinfo is None or current.utcoffset() is None:
        raise ValueError("now must include a timezone")
    policy = policies if policies is not None else DEFAULT_FRESHNESS
    max_age = policy.get(record.category)
    if max_age is None:
        return False
    if max_age < timedelta(0):
        raise ValueError("freshness policy must not be negative")
    age = current.astimezone(UTC) - record.retrieved_at
    return timedelta(0) <= age <= max_age


class PlayerIdentityCrosswalk:
    """Explicit provider-ID mapping; refuses conflicting canonical mappings."""

    def __init__(self) -> None:
        self._mapping: dict[tuple[str, str], str] = {}

    def add(self, provider: str, provider_player_id: str, canonical_player_id: str) -> None:
        key = (provider.strip().lower(), provider_player_id.strip())
        canonical = canonical_player_id.strip()
        if not all(key) or not canonical:
            raise ValueError("provider and player IDs must not be blank")
        existing = self._mapping.get(key)
        if existing is not None and existing != canonical:
            raise ValueError("identity collision: provider ID already maps elsewhere")
        self._mapping[key] = canonical

    def resolve(self, provider: str, provider_player_id: str) -> str | None:
        return self._mapping.get((provider.strip().lower(), provider_player_id.strip()))


class EvidenceConflict(BaseModel):
    model_config = ConfigDict(extra="forbid")

    entity_type: str
    entity_id: str
    category: EvidenceCategory
    values: list[str]
    providers: list[str]
    detected_at: datetime


class ConflictLedger:
    """Detects disagreements; intentionally does not choose a winner."""

    def __init__(self) -> None:
        self._records: list[EvidenceRecord] = []
        self._conflicts: list[EvidenceConflict] = []

    def add(
        self,
        record: EvidenceRecord,
        *,
        detected_at: datetime | None = None,
    ) -> EvidenceConflict | None:
        if record.state != EvidenceState.VERIFIED:
            self._records.append(record)
            return None
        matching = [
            item
            for item in self._records
            if item.state == EvidenceState.VERIFIED
            and item.entity_type == record.entity_type
            and item.entity_id == record.entity_id
            and item.category == record.category
            and item.value != record.value
        ]
        self._records.append(record)
        if not matching:
            return None
        values = sorted({record.value, *(item.value for item in matching)})
        providers = sorted({record.provider, *(item.provider for item in matching)})
        conflict = EvidenceConflict(
            entity_type=record.entity_type,
            entity_id=record.entity_id,
            category=record.category,
            values=values,
            providers=providers,
            detected_at=detected_at or datetime.now(UTC),
        )
        self._conflicts.append(conflict)
        return conflict

    @property
    def conflicts(self) -> tuple[EvidenceConflict, ...]:
        return tuple(self._conflicts)

    @property
    def evidence_count(self) -> int:
        return len(self._records)


def hash_payload(payload: bytes) -> str:
    """Return a SHA-256 digest for permitted payload provenance."""
    return hashlib.sha256(payload).hexdigest()


def validate_availability_state(value: AvailabilityState) -> AvailabilityState:
    return value


def validate_transaction_state(value: TransactionState) -> TransactionState:
    return value
