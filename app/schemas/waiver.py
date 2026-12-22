"""Strict waiver decision and outcome request contracts."""
from datetime import datetime
from typing import Any
from pydantic import BaseModel, ConfigDict, Field
from app.schemas.start_sit import RecommendationExplanation
class WaiverDecisionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    provider: str = Field(min_length=1, max_length=40)
    league_id: str = Field(min_length=1, max_length=160)
    season: int = Field(ge=2000, le=2100)
    week: int = Field(ge=1, le=22)
    season_type: str = Field(pattern="^(REG|PRE|POST)$")
    league_configuration_hash: str = Field(pattern="^[0-9a-f]{64}$")
    add_player_id: str = Field(min_length=1, max_length=160)
    drop_player_id: str = Field(min_length=1, max_length=160)
    add_projected_points: float | None = None
    drop_projected_points: float | None = None
    waiver_deadline_at: datetime
    horizon_weeks: int = Field(default=4, ge=1, le=17)
    explanation: RecommendationExplanation
    evidence_snapshot: dict[str, Any] = Field(default_factory=dict)
class WaiverDecisionCreated(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision_id: str
    decision_digest: str
    status: str
    explanation_report: dict[str, Any]
class WaiverOutcomeCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    acquired: bool
    add_actual_points: float | None = None
    drop_actual_points: float | None = None
    horizon_weeks: int = Field(ge=1, le=17)
    actual_source: str = Field(min_length=1, max_length=120)
    source_record_id: str = Field(min_length=1, max_length=200)
    retrieved_at: datetime
class WaiverOutcomeCreated(BaseModel):
    model_config = ConfigDict(extra="forbid")
    outcome_id: str
    status: str
