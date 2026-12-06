"""Input contract for explainable, evidence-backed fantasy recommendations."""

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, model_validator


class EvidenceImpact(StrEnum):
    ADVANTAGE = "advantage"
    DISADVANTAGE = "disadvantage"
    NEUTRAL = "neutral"


class EvidenceStatus(StrEnum):
    VERIFIED = "verified"
    PROJECTED = "projected"
    ASSUMPTION = "assumption"
    UNKNOWN = "unknown"


class RecommendationType(StrEnum):
    START_SIT = "start_sit"
    WAIVER = "waiver"
    TRADE = "trade"
    RANKING = "ranking"
    DEFENSE = "defense"
    KICKER = "kicker"


class RecommendationEvidence(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: str = Field(min_length=2, max_length=48, pattern=r"^[a-z][a-z0-9_]*$")
    finding: str = Field(min_length=1, max_length=1200)
    impact: EvidenceImpact
    status: EvidenceStatus
    source: str | None = Field(default=None, max_length=200)
    retrieved_at: datetime | None = None
    confidence: float | None = Field(default=None, ge=0, le=1)
    relevance: str | None = Field(default=None, max_length=1200)

    @model_validator(mode="after")
    def validate_provenance(self):
        if self.status != EvidenceStatus.UNKNOWN and (
            not self.source or self.retrieved_at is None
        ):
            raise ValueError("non-unknown evidence requires a source and retrieval timestamp")
        if self.retrieved_at is not None and (
            self.retrieved_at.tzinfo is None or self.retrieved_at.utcoffset() is None
        ):
            raise ValueError("retrieved_at must include a timezone")
        if self.status == EvidenceStatus.UNKNOWN and self.impact != EvidenceImpact.NEUTRAL:
            raise ValueError("unknown evidence must have neutral impact")
        return self


class RecommendationAlternative(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str = Field(min_length=1, max_length=160)
    rationale: str = Field(min_length=1, max_length=1200)
    advantages: list[str] = Field(default_factory=list, max_length=20)
    disadvantages: list[str] = Field(default_factory=list, max_length=20)


class RecommendationExplanationInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    recommendation_type: RecommendationType
    why: str = Field(min_length=1, max_length=2000)
    evidence: list[RecommendationEvidence] = Field(min_length=1, max_length=100)
    alternatives: list[RecommendationAlternative] = Field(min_length=1, max_length=20)
    weather_relevant: bool = True
    waiver_candidates_reviewed: bool
    waiver_activity_reviewed: bool
    no_material_disadvantages_identified: bool = False
    disadvantage_absence_reason: str | None = Field(default=None, max_length=1200)

    @model_validator(mode="after")
    def validate_disadvantage_explanation(self):
        has_advantage = any(
            item.impact == EvidenceImpact.ADVANTAGE for item in self.evidence
        )
        if not has_advantage:
            raise ValueError("at least one evidence-backed advantage is required")
        has_disadvantage = any(
            item.impact == EvidenceImpact.DISADVANTAGE for item in self.evidence
        )
        if not has_disadvantage and not (
            self.no_material_disadvantages_identified and self.disadvantage_absence_reason
        ):
            raise ValueError(
                "provide disadvantage evidence or explicitly explain why no material "
                "disadvantages were identified"
            )
        if has_disadvantage and self.no_material_disadvantages_identified:
            raise ValueError("do not mark no-material-disadvantages when risks are listed")
        return self
