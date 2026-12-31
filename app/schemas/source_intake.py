"""Operator-facing schemas for source intake and forecast adjudication."""
from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class SourceFeedConfiguration(BaseModel):
    model_config = ConfigDict(extra="forbid")

    feed_urls: list[str] = Field(default_factory=list, max_length=10)


class SourceClaimCreate(BaseModel):
    """A human-reviewed claim; source authorization is rechecked by the service."""

    model_config = ConfigDict(extra="forbid")

    category: str = Field(min_length=1, max_length=80)
    source_key: str = Field(min_length=1, max_length=80)
    publisher_name: str = Field(min_length=1, max_length=160)
    publisher_url: str = Field(min_length=1, max_length=1000)
    author_name: str | None = Field(default=None, max_length=160)
    subject_type: str = Field(min_length=1, max_length=40)
    subject_id: str = Field(min_length=1, max_length=160)
    claim_type: str = Field(min_length=1, max_length=80)
    evidence_class: Literal[
        "verified_fact", "reported_fact", "projection", "opinion", "rumor", "correction"
    ]
    claim_text: str = Field(min_length=1)
    published_at: datetime
    captured_at: datetime
    effective_at: datetime | None = None
    forecast_probability: float | None = Field(default=None, ge=0, le=1)
    independence_cluster_id: str | None = Field(default=None, max_length=160)
    correction_of_id: str | None = Field(default=None, max_length=36)
    metadata_json: dict[str, Any] = Field(default_factory=dict)


class SourceForecastOutcomeCreate(BaseModel):
    """Outcome evidence for a previously captured probabilistic source claim."""

    model_config = ConfigDict(extra="forbid")

    actual_outcome: bool
    target_at: datetime
    resolved_at: datetime
    outcome_definition_version: str = Field(min_length=1, max_length=80)
    baseline_probability: float | None = Field(default=None, ge=0, le=1)


class SourceAdjudicationCreate(BaseModel):
    """Append-only human adjudication event for a source forecast."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["pending", "provisional", "resolved", "disputed", "overturned"]
    reviewer: str = Field(min_length=1, max_length=160)
    reason: str = Field(min_length=1)
    recorded_at: datetime
    actual_outcome: bool | None = None
    outcome_definition_version: str | None = Field(default=None, max_length=80)
    evaluation_id: str | None = Field(default=None, max_length=36)
    evidence_urls: list[str] = Field(default_factory=list, max_length=20)



class SourceGovernanceCreate(BaseModel):
    """Operator-reviewed authorization policy for an exact registered source."""

    model_config = ConfigDict(extra="forbid")

    trust_tier: Literal[
        "primary_authorized", "secondary_corroboration", "community_unverified", "unknown"
    ]
    license_status: Literal["confirmed", "unknown", "restricted"]
    timestamp_semantics: Literal[
        "source_observed_at", "published_at", "retrieved_only", "unknown"
    ]
    supported_entity_types: list[Literal["player", "team"]] = Field(min_length=1, max_length=2)
    freshness_seconds: dict[str, int] = Field(min_length=1, max_length=30)
    policy_version: str = Field(min_length=1, max_length=40)
    reviewed_by: str = Field(min_length=1, max_length=160)
    review_reference: str = Field(min_length=1, max_length=500)
    reviewed_at: datetime
    active: bool = False

    @field_validator("policy_version", "reviewed_by", "review_reference")
    @classmethod
    def strip_nonblank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("policy version and review provenance must not be blank")
        return value

    @field_validator("freshness_seconds", mode="before")
    @classmethod
    def normalize_freshness_policy(cls, value):
        if not isinstance(value, dict):
            raise ValueError("freshness_seconds must be a category-to-age mapping")
        normalized = {}
        for category, age in value.items():
            key = str(category).strip().lower()
            if not key or isinstance(age, bool) or not isinstance(age, int) or age <= 0:
                raise ValueError("freshness limits require nonblank categories and positive integer ages")
            normalized[key] = age
        return normalized

    @field_validator("reviewed_at")
    @classmethod
    def require_aware_review_time(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("reviewed_at must include a timezone")
        if value.astimezone(UTC) > datetime.now(UTC):
            raise ValueError("reviewed_at cannot be in the future")
        return value.astimezone(UTC)

    @model_validator(mode="after")
    def validate_policy(self):
        if len(set(self.supported_entity_types)) != len(self.supported_entity_types):
            raise ValueError("supported_entity_types must be unique")
        for category, age in self.freshness_seconds.items():
            if not category.strip() or isinstance(age, bool) or age <= 0:
                raise ValueError("freshness limits must use nonblank categories and positive integer ages")
        if self.active and (
            self.trust_tier not in {"primary_authorized", "secondary_corroboration"}
            or self.license_status != "confirmed"
            or self.timestamp_semantics not in {"source_observed_at", "published_at"}
        ):
            raise ValueError("active governance requires authorized trust, confirmed license and point-in-time timestamps")
        return self
