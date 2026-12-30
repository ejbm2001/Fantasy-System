from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.explanation import RecommendationExplanationInput


class WaiverDecisionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision_key: str = Field(min_length=1, max_length=200)
    provider: str = Field(min_length=1, max_length=40)
    league_id: str = Field(min_length=1, max_length=160)
    league_configuration_hash: str = Field(min_length=64, max_length=64)
    season: int = Field(ge=2000, le=2100)
    week: int = Field(ge=1, le=22)
    add_player_id: str = Field(min_length=1, max_length=160)
    drop_player_id: str = Field(min_length=1, max_length=160)
    waiver_priority: int | None = Field(default=None, ge=1)
    move_intent: str = Field(pattern="^(temporary|permanent)$")
    short_term_weeks: int = Field(default=1, ge=1, le=6)
    model_version: str = Field(min_length=1, max_length=80)
    add_projected_points: float
    drop_projected_points: float
    roster_snapshot: dict[str, Any]
    evidence_snapshot: dict[str, Any]
    explanation: RecommendationExplanationInput
    waiver_deadline_at: datetime


class WaiverOutcomeCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    acquisition_status: str = Field(pattern="^(acquired|not_acquired|unknown)$")
    acquisition_source: str = Field(min_length=1, max_length=120)
    acquisition_record_id: str = Field(min_length=1, max_length=200)
    horizon_weeks: int = Field(ge=1, le=17)
    retrieved_at: datetime
    add_actual_points: float | None = None
    drop_actual_points: float | None = None
    add_actual_source: str | None = Field(default=None, max_length=120)
    drop_actual_source: str | None = Field(default=None, max_length=120)
    add_source_record_id: str | None = Field(default=None, max_length=200)
    drop_source_record_id: str | None = Field(default=None, max_length=200)


class WaiverDecisionCreated(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision_id: str
    decision_digest: str = Field(min_length=64, max_length=64)
    status: str
    explanation_report: dict[str, Any]


class WaiverOutcomeCreated(BaseModel):
    model_config = ConfigDict(extra="forbid")

    outcome_id: str
    status: str
