from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.explanation import RecommendationExplanationInput


class StartSitDecisionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision_key: str = Field(min_length=1, max_length=200)
    provider: str = Field(min_length=1, max_length=40)
    league_id: str = Field(min_length=1, max_length=160)
    league_configuration_hash: str = Field(min_length=64, max_length=64)
    season: int = Field(ge=2000, le=2100)
    week: int = Field(ge=1, le=22)
    season_type: str = Field(default="REG", pattern="^(REG|POST)$")
    lineup_slot: str = Field(min_length=1, max_length=24)
    scoring_format: str = Field(min_length=1, max_length=40)
    recommended_player_id: str = Field(min_length=1, max_length=160)
    alternative_player_id: str = Field(min_length=1, max_length=160)
    recommended_position: str | None = Field(default=None, max_length=8)
    alternative_position: str | None = Field(default=None, max_length=8)
    recommended_eligibility_verified: bool
    alternative_eligibility_verified: bool
    recommended_projected_points: float
    alternative_projected_points: float
    confidence: float | None = Field(default=None, ge=0, le=1)
    model_version: str = Field(min_length=1, max_length=80)
    roster_snapshot: dict[str, Any]
    evidence_snapshot: dict[str, Any]
    explanation: RecommendationExplanationInput
    lock_at: datetime
    recommended_kickoff_at: datetime
    alternative_kickoff_at: datetime


class StartSitDecisionCreated(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision_id: str
    decision_digest: str = Field(min_length=64, max_length=64)
    status: str
    explanation_report: dict[str, Any]
