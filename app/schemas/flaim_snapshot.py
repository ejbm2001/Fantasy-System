from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class FlaimYahooSnapshotUpload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    snapshot: dict[str, Any] = Field()


class FlaimYahooSnapshotReceipt(BaseModel):
    id: str
    provider_league_id: str
    provider_team_id: str
    season: int
    verification_state: str
    source_authority: str
    retrieved_at: str
    snapshot_sha256: str
