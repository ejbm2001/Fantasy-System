from datetime import UTC, datetime, timedelta
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, field_validator

INTEGRITY_POLICY_VERSION = "0.1.1"


class EvidenceStatus(StrEnum):
    VERIFIED = "verified"
    INFERRED = "inferred"
    UNKNOWN = "unknown"


class PlayerIdentityEvidence(BaseModel):
    """A player identity assertion with source provenance and retrieval time."""

    model_config = ConfigDict(extra="forbid")

    provider: str = Field(min_length=1, max_length=80)
    provider_player_id: str = Field(min_length=1, max_length=120)
    player_name: str = Field(min_length=1, max_length=160)
    team_abbreviation: str | None = Field(default=None, max_length=8)
    status: EvidenceStatus
    retrieved_at: datetime
    source_url: str | None = Field(default=None, max_length=500)

    @field_validator("provider", "provider_player_id", "player_name")
    @classmethod
    def strip_required_text(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Value must contain non-whitespace characters")
        return cleaned

    @field_validator("team_abbreviation")
    @classmethod
    def normalize_team_abbreviation(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip().upper()
        return cleaned or None

    @field_validator("retrieved_at")
    @classmethod
    def require_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("retrieved_at must include a timezone")
        return value.astimezone(UTC)


def evidence_is_fresh(
    retrieved_at: datetime,
    *,
    now: datetime | None = None,
    max_age: timedelta = timedelta(hours=24),
) -> bool:
    """Evaluate evidence against an explicit, caller-selected freshness window."""
    if max_age < timedelta(0):
        raise ValueError("max_age must not be negative")

    current = now or datetime.now(UTC)
    if current.tzinfo is None or current.utcoffset() is None:
        raise ValueError("now must include a timezone")
    if retrieved_at.tzinfo is None or retrieved_at.utcoffset() is None:
        raise ValueError("retrieved_at must include a timezone")
    age = current.astimezone(UTC) - retrieved_at.astimezone(UTC)
    return timedelta(0) <= age <= max_age
