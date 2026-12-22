"""Auditable user override record; preserves the original recommendation."""
from dataclasses import dataclass
from datetime import datetime
import hashlib,json
from sqlalchemy import event,select
from sqlalchemy.orm import Session
from app.db.predictions import StartSitDecisionRow,UserOverrideRow

@dataclass(frozen=True)
class LineupOverride:
    owner_id:str
    league_id:str
    week:int
    lineup_slot:str
    original_player_id:str
    override_player_id:str
    reason:str
    authorized:bool
    created_at:datetime

def validate_lineup_override(value:LineupOverride)->dict:
    if not value.owner_id.strip() or not value.league_id.strip() or not value.lineup_slot.strip():raise ValueError("override tenant and league context are required")
    if value.original_player_id==value.override_player_id:raise ValueError("override must change the selected player")
    if not value.reason.strip() or not value.authorized:raise PermissionError("explicit authorized user override and reason are required")
    if value.created_at.tzinfo is None or value.created_at.utcoffset() is None:raise ValueError("override timestamp must be timezone-aware")
    return {"owner_id":value.owner_id,"league_id":value.league_id,"week":value.week,
        "lineup_slot":value.lineup_slot,"original_player_id":value.original_player_id,
        "override_player_id":value.override_player_id,"reason":value.reason,
        "authorized":True,"created_at":value.created_at.isoformat(),"original_recommendation_preserved":True}

def record_lineup_override(session:Session,*,owner_id:str,decision_id:str,
        override_player_id:str,reason:str,created_at:datetime,
        eligibility_verified:bool=False)->UserOverrideRow:
    if not eligibility_verified:raise PermissionError("override player eligibility must be verified before recording")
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
