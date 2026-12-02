from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class LeagueProfileResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider: str = Field(min_length=1, max_length=40)
    provider_league_id: str = Field(min_length=1, max_length=160)
    provider_team_id: str | None
    season: int
    configuration: dict[str, Any]
    configuration_hash: str = Field(min_length=64, max_length=64)
    verification_state: str
    retrieved_at: datetime
