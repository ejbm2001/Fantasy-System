"""Operator-facing schemas for source intake and forecast adjudication."""
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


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
