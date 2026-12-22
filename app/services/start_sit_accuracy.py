"""Append-only paired start/sit decision and accuracy persistence."""
import hashlib,json,math
from datetime import datetime
from sqlalchemy import event,select,func
from sqlalchemy.orm import Session
from app.db.predictions import StartSitDecisionRow,StartSitOutcomeRow

def _digest(payload):
    return hashlib.sha256(json.dumps(payload,sort_keys=True,separators=(",",":"),default=str).encode()).hexdigest()

def _parse_stamp(value,key):
    if isinstance(value,str):
        try:value=datetime.fromisoformat(value.replace("Z","+00:00"))
        except ValueError as exc:raise ValueError(f"{key} must be an ISO timestamp") from exc
    if not isinstance(value,datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{key} must be a future timezone-aware timestamp")
    return value

def record_start_sit_decision(session:Session,*,owner_id:str,issued_at:datetime,
                              league_truth_verified:bool,**payload)->StartSitDecisionRow:
    if not owner_id.strip() or not league_truth_verified:raise ValueError("authenticated tenant and verified league truth required")
    required=("provider","league_id","season","week","season_type","recommended_player_id","alternative_player_id","recommended_projected_points","alternative_projected_points")
    if any(key not in payload for key in required):raise ValueError("start/sit decision is missing required identity fields")
    if payload["recommended_player_id"]==payload["alternative_player_id"]:raise ValueError("start/sit candidates must differ")
    if not all(math.isfinite(float(payload[k])) for k in ("recommended_projected_points","alternative_projected_points")):raise ValueError("projection values must be finite")
    if issued_at.tzinfo is None or issued_at.utcoffset() is None:raise ValueError("issued_at must be timezone-aware")
    stamps={key:_parse_stamp(payload.get(key),key) for key in ("lock_at","recommended_kickoff_at","alternative_kickoff_at")}
    if any(value<=issued_at for value in stamps.values()):raise ValueError("lock and kickoff must occur after decision issue time")
    if stamps["lock_at"]>min(stamps["recommended_kickoff_at"],stamps["alternative_kickoff_at"]):raise ValueError("lineup lock cannot occur after candidate kickoff")
    # Store JSON-safe ISO strings, never raw datetime objects in JSON columns.
    for key,value in stamps.items():payload[key]=value.isoformat()
    snapshot={"league_truth_verified":True,**payload}
    row=StartSitDecisionRow(owner_id=owner_id,provider=payload["provider"],league_id=payload["league_id"],
        season=payload["season"],week=payload["week"],season_type=payload["season_type"],
        recommended_player_id=payload["recommended_player_id"],alternative_player_id=payload["alternative_player_id"],
        recommended_projected_points=float(payload["recommended_projected_points"]),
        alternative_projected_points=float(payload["alternative_projected_points"]),
        decision_snapshot=snapshot,decision_digest=_digest({"owner_id":owner_id,"issued_at":issued_at.isoformat(),"snapshot":snapshot}),issued_at=issued_at)
    session.add(row);session.flush();return row

def record_start_sit_outcome(session:Session,*,owner_id:str,decision_id:str,
        recommended_actual_points:float,alternative_actual_points:float,actual_source:str,
        source_record_id:str,retrieved_at:datetime,scored_at:datetime)->StartSitOutcomeRow:
    decision=session.scalar(select(StartSitDecisionRow).where(StartSitDecisionRow.id==decision_id,StartSitDecisionRow.owner_id==owner_id))
    if decision is None:raise LookupError("decision not found for authenticated tenant")
    vals=(recommended_actual_points,alternative_actual_points)
    if any(not math.isfinite(float(v)) for v in vals):raise ValueError("actual scores must be finite")
    if not actual_source.strip() or not source_record_id.strip():raise ValueError("outcome provenance is required")
    if any(x.tzinfo is None or x.utcoffset() is None for x in (retrieved_at,scored_at)) or scored_at<retrieved_at:raise ValueError("outcome timestamps are invalid")
    snapshot=decision.decision_snapshot
    kickoffs=[_parse_stamp(snapshot.get(k),k) for k in ("recommended_kickoff_at","alternative_kickoff_at")]
    if retrieved_at<max(kickoffs):raise ValueError("start/sit outcomes cannot be scored before both games finish")
    row=StartSitOutcomeRow(decision_id=decision_id,recommended_actual_points=float(vals[0]),alternative_actual_points=float(vals[1]),actual_source=actual_source,source_record_id=source_record_id,retrieved_at=retrieved_at,scored_at=scored_at)
    session.add(row);session.flush();return row

def start_sit_accuracy_report(session:Session,*,owner_id:str,season:int,week:int|None=None,season_type:str="REG",league_id:str|None=None)->dict:
    q=select(StartSitDecisionRow,StartSitOutcomeRow).join(StartSitOutcomeRow,StartSitOutcomeRow.decision_id==StartSitDecisionRow.id).where(StartSitDecisionRow.owner_id==owner_id,StartSitDecisionRow.season==season,StartSitDecisionRow.season_type==season_type)
    if week is not None:q=q.where(StartSitDecisionRow.week==week)
    if league_id is not None:q=q.where(StartSitDecisionRow.league_id==league_id)
    rows=session.execute(q).all()
    wins=sum((o.recommended_actual_points>o.alternative_actual_points)==(d.recommended_projected_points>d.alternative_projected_points) for d,o in rows)
    total=session.scalar(select(func.count()).select_from(StartSitDecisionRow).where(StartSitDecisionRow.owner_id==owner_id,StartSitDecisionRow.season==season)) or 0
    return {"scored_decisions":len(rows),"correct_preference_count":wins,"preference_accuracy":round(wins/len(rows),4) if rows else None,"unscored_decisions":max(0,total-len(rows)),"calibration":"not_claimed_from_small_sample"}

@event.listens_for(StartSitDecisionRow,"before_update")
@event.listens_for(StartSitDecisionRow,"before_delete")
@event.listens_for(StartSitOutcomeRow,"before_update")
@event.listens_for(StartSitOutcomeRow,"before_delete")
def _immutable(mapper,connection,target):raise ValueError("start/sit ledger rows are append-only")
