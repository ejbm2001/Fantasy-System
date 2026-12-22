"""Authenticated principal returned only after cryptographic token validation."""
from pydantic import BaseModel, ConfigDict, Field

class AuthenticatedUser(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    user_id: str = Field(min_length=1, max_length=160)
