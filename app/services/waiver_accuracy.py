"""Tenant-scoped append-only waiver decision and outcome accounting."""
import hashlib,json,math
from datetime import datetime
from sqlalchemy import event,select,func
from sqlalchemy.orm import Session
from app.db.predictions import WaiverDecisionRow,WaiverOutcomeRow

def _digest(value): return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(",",":"),default=str).encode()).hexdigest()

def record_waiver_decision(session:Session,*,owner_id:str,issued_at:datetime,**payload)->WaiverDecisionRow:
    if not owner_id.strip(): raise ValueError("authenticated owner is required")
    required=("provider","league_id","season","week","season_type","add_player_id","drop_player_id","horizon_weeks")
    if any(k not in payload for k in required): raise ValueError("waiver decision is missing required identity fields")
    if payload["add_player_id"]==payload["drop_player_id"]: raise ValueError("add and drop player must differ")
    if issued_at.tzinfo is None or issued_at.utcoffset() is None: raise ValueError("issued_at must be timezone-aware")
    for key in ("add_projected_points","drop_projected_points"):
        if payload.get(key) is not None and not math.isfinite(float(payload[key])): raise ValueError("projected points must be finite")
    snapshot=dict(payload)
    row=WaiverDecisionRow(owner_id=owner_id,provider=payload["provider"],league_id=payload["league_id"],season=payload["season"],week=payload["week"],season_type=payload["season_type"],add_player_id=payload["add_player_id"],drop_player_id=payload["drop_player_id"],add_projected_points=payload.get("add_projected_points"),drop_projected_points=payload.get("drop_projected_points"),horizon_weeks=payload["horizon_weeks"],decision_snapshot=snapshot,decision_digest=_digest({"owner_id":owner_id,"issued_at":issued_at.isoformat(),"snapshot":snapshot}),issued_at=issued_at)
    session.add(row);session.flush();return row

def record_waiver_outcome(session:Session,*,owner_id:str,decision_id:str,acquired:bool,add_actual_points:float|None,drop_actual_points:float|None,horizon_weeks:int,actual_source:str,source_record_id:str,retrieved_at:datetime,scored_at:datetime)->WaiverOutcomeRow:
    decision=session.scalar(select(WaiverDecisionRow).where(WaiverDecisionRow.id==decision_id,WaiverDecisionRow.owner_id==owner_id))
    if decision is None: raise LookupError("waiver decision not found for authenticated tenant")
    if horizon_weeks<1 or horizon_weeks>17 or horizon_weeks>decision.horizon_weeks: raise ValueError("horizon must be within the captured decision horizon")
    if not actual_source.strip() or not source_record_id.strip(): raise ValueError("outcome provenance is required")
    if any(x.tzinfo is None or x.utcoffset() is None for x in (retrieved_at,scored_at)) or scored_at<retrieved_at: raise ValueError("outcome timestamps are invalid")
    if not acquired and add_actual_points is not None: raise ValueError("an unacquired player cannot have realized add points")
    for value in (add_actual_points,drop_actual_points):
        if value is not None and not math.isfinite(float(value)): raise ValueError("actual points must be finite")
    row=WaiverOutcomeRow(decision_id=decision_id,acquired=bool(acquired),add_actual_points=add_actual_points,drop_actual_points=drop_actual_points,horizon_weeks=horizon_weeks,actual_source=actual_source,source_record_id=source_record_id,retrieved_at=retrieved_at,scored_at=scored_at)
    session.add(row);session.flush();return row

def waiver_accuracy_report(session:Session,*,owner_id:str,season:int,week:int|None=None,league_id:str|None=None,horizon_weeks:int|None=None)->dict:
    q=select(WaiverDecisionRow,WaiverOutcomeRow).join(WaiverOutcomeRow,WaiverOutcomeRow.decision_id==WaiverDecisionRow.id).where(WaiverDecisionRow.owner_id==owner_id,WaiverDecisionRow.season==season)
    if week is not None:q=q.where(WaiverDecisionRow.week==week)
    if league_id is not None:q=q.where(WaiverDecisionRow.league_id==league_id)
    if horizon_weeks is not None:q=q.where(WaiverOutcomeRow.horizon_weeks==horizon_weeks)
    rows=session.execute(q).all()
    acquired=sum(o.acquired for _,o in rows)
    values=[(o.add_actual_points or 0)-(o.drop_actual_points or 0) for _,o in rows if o.add_actual_points is not None and o.drop_actual_points is not None]
    return {"scored_outcomes":len(rows),"acquisitions":acquired,"acquisition_rate":round(acquired/len(rows),4) if rows else None,"mean_add_minus_drop_points":round(sum(values)/len(values),4) if values else None,"horizon_weeks":horizon_weeks,"calibration":"not_claimed_from_small_sample"}

@event.listens_for(WaiverDecisionRow,"before_update")
@event.listens_for(WaiverDecisionRow,"before_delete")
@event.listens_for(WaiverOutcomeRow,"before_update")
@event.listens_for(WaiverOutcomeRow,"before_delete")
def _immutable(mapper,connection,target): raise ValueError("waiver ledger rows are append-only")
