from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator


class PlatformProjectionSnapshot(BaseModel):
    """Immutable, timestamped platform baseline captured beside a D.N.A. forecast."""

    model_config = ConfigDict(extra="forbid")

    platform_name: str = Field(min_length=1, max_length=80)
    source_record_id: str = Field(min_length=1, max_length=200)
    player_id: str = Field(min_length=1, max_length=160)
    position: str = Field(min_length=1, max_length=8)
    projected_points: float
    scoring_format: str = Field(pattern="^(ppr|half_ppr|non_ppr|custom)$")
    league_configuration_hash: str = Field(min_length=64, max_length=64)
    observed_at: datetime
    retrieved_at: datetime

    @field_validator("observed_at", "retrieved_at")
    @classmethod
    def require_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("platform projection timestamps must include a timezone")
        return value


class PredictionCaptureCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    prediction_key: str = Field(min_length=1, max_length=200)
    provider: str = Field(min_length=1, max_length=40)
    league_id: str = Field(min_length=1, max_length=160)
    league_configuration_hash: str = Field(min_length=64, max_length=64)
    season: int = Field(ge=2000, le=2100)
    week: int = Field(ge=1, le=22)
    season_type: str = Field(default="REG", pattern="^(REG|POST)$")
    subject_id: str = Field(min_length=1, max_length=160)
    position: str | None = Field(default=None, max_length=8)
    scoring_format: str = Field(pattern="^(ppr|half_ppr|non_ppr|custom)$")
    confidence: float | None = Field(default=None, ge=0, le=1)
    model_version: str = Field(min_length=1, max_length=80)
    platform_projection: PlatformProjectionSnapshot | None = None


class YahooDisconnectRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider_user_id: str = Field(min_length=1, max_length=160)
