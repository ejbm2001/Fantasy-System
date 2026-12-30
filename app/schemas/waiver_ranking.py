"""Authenticated D.N.A. waiver-ranking API request contract."""
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class WaiverRankingRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    season: int = Field(ge=2000, le=2100)
    week: int = Field(ge=1, le=22)
    candidates: list[dict[str, Any]] = Field(min_length=1, max_length=300)
    top_n: int = Field(default=5, ge=1, le=25)
    positions: list[str] = Field(
        default_factory=lambda: ["QB", "RB", "WR", "TE", "K", "DEF"],
        min_length=1,
        max_length=6,
    )
