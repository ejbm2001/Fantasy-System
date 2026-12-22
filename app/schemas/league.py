"""Tenant-safe league profile response schema."""
from datetime import datetime
from typing import Any
from pydantic import BaseModel, ConfigDict, Field
class LeagueProfileResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", from_attributes=True)
    provider: str = Field(min_length=1, max_length=40)
    provider_league_id: str = Field(min_length=1, max_length=160)
    provider_team_id: str | None = Field(default=None, max_length=160)
    season: int = Field(ge=2000, le=2100)
    configuration: dict[str, Any]
    configuration_hash: str = Field(pattern="^[0-9a-f]{64}$")
    verification_state: str = Field(min_length=1, max_length=40)
    retrieved_at: datetime
