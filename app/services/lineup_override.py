"""Start/sit request and immutable decision response contracts."""
from datetime import datetime
from typing import Any
from pydantic import BaseModel, ConfigDict, Field
class ExplanationEvidence(BaseModel):
    model_config = ConfigDict(extra="forbid")
    category: str = Field(min_length=1, max_length=80)
    statement: str = Field(min_length=1, max_length=1000)
    source: str = Field(min_length=1, max_length=500)
    retrieved_at: datetime
    state: str = Field(pattern="^(verified|inferred|unknown|conflicted)$")
class RecommendationExplanation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    recommendation_type: str = Field(pattern="^(start_sit|waiver)$")
    summary: str = Field(min_length=1, max_length=2000)
    evidence: list[ExplanationEvidence] = Field(min_length=1, max_length=40)
    risks: list[str] = Field(default_factory=list, max_length=20)
    alternatives: list[str] = Field(default_factory=list, max_length=20)
class StartSitDecisionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    provider: str = Field(min_length=1, max_length=40)
    league_id: str = Field(min_length=1, max_length=160)
    season: int = Field(ge=2000, le=2100)
    week: int = Field(ge=1, le=22)
    season_type: str = Field(pattern="^(REG|PRE|POST)$")
    league_configuration_hash: str = Field(pattern="^[0-9a-f]{64}$")
    lineup_slot: str = Field(min_length=1, max_length=20)
    recommended_player_id: str = Field(min_length=1, max_length=160)
    alternative_player_id: str = Field(min_length=1, max_length=160)
    recommended_projected_points: float | None = None
    alternative_projected_points: float | None = None
    recommended_eligibility_verified: bool = False
    alternative_eligibility_verified: bool = False
    recommended_position: str | None = None
    alternative_position: str | None = None
    recommended_kickoff_at: datetime
    alternative_kickoff_at: datetime
    lock_at: datetime
    scoring_format: str = Field(min_length=1, max_length=40)
    confidence: float | None = Field(default=None, ge=0, le=1)
    model_version: str = Field(default="server", min_length=1, max_length=120)
    explanation: RecommendationExplanation
    evidence_snapshot: dict[str, Any] = Field(default_factory=dict)
class StartSitDecisionCreated(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision_id: str
    decision_digest: str
    status: str
    explanation_report: dict[str, Any]

class StartSitOutcomeCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    recommended_source_record_id: str = Field(min_length=1, max_length=200)
    alternative_source_record_id: str = Field(min_length=1, max_length=200)
class StartSitOutcomeCreated(BaseModel):
    model_config = ConfigDict(extra="forbid")
    outcome_id: str
    status: str

import hashlib,json
from sqlalchemy import event,select
from sqlalchemy.orm import Session
from app.db.predictions import StartSitDecisionRow,UserOverrideRow

def record_lineup_override(session:Session,*,owner_id:str,decision_id:str,
        override_player_id:str,reason:str,created_at:datetime)->UserOverrideRow:
    decision=session.scalar(select(StartSitDecisionRow).where(
        StartSitDecisionRow.id==decision_id,StartSitDecisionRow.owner_id==owner_id))
    if decision is None:raise LookupError("start/sit decision not found for authenticated tenant")
    snapshot=decision.decision_snapshot
    record=LineupOverride(owner_id,decision.league_id,decision.week,
        str(snapshot.get("lineup_slot") or ""),decision.recommended_player_id,
        override_player_id,reason,True,created_at)
    validated=validate_lineup_override(record)
    digest=hashlib.sha256(json.dumps(validated,sort_keys=True,separators=(",",":")).encode()).hexdigest()
    row=UserOverrideRow(owner_id=owner_id,decision_id=decision_id,league_id=decision.league_id,
        season=decision.season,week=decision.week,lineup_slot=record.lineup_slot,
        original_player_id=decision.recommended_player_id,override_player_id=override_player_id,
        reason=reason,override_digest=digest,created_at=created_at)
    session.add(row);session.flush();return row

@event.listens_for(UserOverrideRow,"before_update")
@event.listens_for(UserOverrideRow,"before_delete")
def _immutable(mapper,connection,target):raise ValueError("lineup override audit rows are append-only")
