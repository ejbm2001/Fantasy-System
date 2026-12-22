"""Strict prediction capture and account-disconnect request schemas."""
from datetime import datetime
from pydantic import BaseModel, ConfigDict, Field
class PredictionCaptureCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    prediction_key: str = Field(min_length=1, max_length=200)
    provider: str = Field(min_length=1, max_length=40)
    league_id: str = Field(min_length=1, max_length=160)
    season: int = Field(ge=2000, le=2100)
    week: int = Field(ge=1, le=22)
    season_type: str = Field(pattern="^(REG|PRE|POST)$")
    subject_id: str = Field(min_length=1, max_length=160)
    position: str = Field(min_length=1, max_length=12)
    scoring_format: str = Field(min_length=1, max_length=40)
    league_configuration_hash: str = Field(pattern="^[0-9a-f]{64}$")
    confidence: float | None = Field(default=None, ge=0, le=1)
    model_version: str = Field(min_length=1, max_length=120)
class YahooDisconnectRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    provider_user_id: str = Field(min_length=1, max_length=160)

class PredictionOutcomeCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    actual_value: float
    actual_source: str = Field(min_length=1, max_length=120)
    source_record_id: str = Field(min_length=1, max_length=200)
    retrieved_at: datetime
