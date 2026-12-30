"""Authenticated full-lineup matchup forecast API contract."""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.services.joint_scenario_generator import JointScenarioGenerationRequest


class MatchupForecastRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    season: int = Field(ge=2000, le=2100)
    week: int = Field(ge=1, le=22)
    season_type: Literal["REG", "POST"] = "REG"
    forecast_key: str = Field(min_length=1, max_length=200)
    event_definition_version: str = Field(min_length=1, max_length=80)
    event_description: str = Field(min_length=1, max_length=500)
    generation_request: JointScenarioGenerationRequest
