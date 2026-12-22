"""Health response schema; reports process state, not provider health."""
from pydantic import BaseModel, ConfigDict, Field
class HealthResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: str = Field(pattern="^ok$")
    service: str = Field(min_length=1, max_length=160)
    environment: str = Field(min_length=1, max_length=40)
    integrity_policy_version: str = Field(min_length=1, max_length=80)
