from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class Provenance(BaseModel):
    source: str = Field(min_length=1)
    retrieved_at: datetime
    verification_status: Literal["verified", "inferred", "unknown", "conflicted"] = "unknown"


class LeagueConfigInput(BaseModel):
    provider: str = Field(min_length=1)
    provider_league_id: str = Field(min_length=1)
    display_name: str = Field(min_length=1)
    season: int = Field(ge=2000, le=2100)
    scoring_format: str = Field(min_length=1)
    provenance: Provenance


class SafetyDecision(BaseModel):
    allowed: bool
    reasons: list[str]
    model_config = ConfigDict(frozen=True)
