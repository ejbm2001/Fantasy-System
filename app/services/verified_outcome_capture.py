"""Create ledger outcomes only from previously ingested verified actual-stat evidence."""
import json
from datetime import UTC,datetime
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.db.models import EvidenceRow
from app.db.predictions import PredictionRow,StartSitDecisionRow
from app.services.integrity_firewall import EvidenceCategory
from app.services.prediction_outcomes import record_prediction_outcome
from app.services.start_sit_accuracy import record_start_sit_outcome

def _utc(value):
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)

def _actual(session,*,player_id,source_record_id,season,week,season_type,scoring_format):
    row=session.scalar(select(EvidenceRow).where(EvidenceRow.entity_id==player_id,
        EvidenceRow.category==EvidenceCategory.ACTUAL_STATS.value,
        EvidenceRow.source_record_id==source_record_id,EvidenceRow.state=="verified"))
    if row is None:raise LookupError("verified actual-stat evidence not found")
    try:payload=json.loads(row.value)
    except (TypeError,ValueError) as exc:raise ValueError("actual-stat evidence payload is invalid") from exc
    expected={"player_id":player_id,"season":season,"week":week,"season_type":season_type,"scoring_format":scoring_format}
    if any(payload.get(k)!=v for k,v in expected.items()):raise ValueError("actual-stat evidence does not match the captured prediction context")
    return row,payload

def capture_prediction_outcome_from_evidence(session:Session,*,owner_id:str,prediction_id:str,
        source_record_id:str,scored_at:datetime):
    prediction=session.scalar(select(PredictionRow).where(PredictionRow.id==prediction_id,PredictionRow.owner_id==owner_id))
    if prediction is None:raise LookupError("prediction not found for authenticated tenant")
    row,payload=_actual(session,player_id=prediction.subject_id,source_record_id=source_record_id,
        season=prediction.season,week=prediction.week,season_type=prediction.season_type,
        scoring_format=prediction.scoring_format)
    return record_prediction_outcome(session,owner_id=owner_id,prediction_id=prediction_id,
        actual_value=payload["actual_points"],actual_source=row.provider,source_record_id=row.source_record_id,
        retrieved_at=_utc(row.retrieved_at),scored_at=scored_at)

def capture_start_sit_outcome_from_evidence(session:Session,*,owner_id:str,decision_id:str,
        recommended_source_record_id:str,alternative_source_record_id:str,scored_at:datetime):
    decision=session.scalar(select(StartSitDecisionRow).where(StartSitDecisionRow.id==decision_id,StartSitDecisionRow.owner_id==owner_id))
    if decision is None:raise LookupError("start/sit decision not found for authenticated tenant")
    snap=decision.decision_snapshot
    a,ap=_actual(session,player_id=decision.recommended_player_id,source_record_id=recommended_source_record_id,
        season=decision.season,week=decision.week,season_type=decision.season_type,scoring_format=snap["scoring_format"])
    b,bp=_actual(session,player_id=decision.alternative_player_id,source_record_id=alternative_source_record_id,
        season=decision.season,week=decision.week,season_type=decision.season_type,scoring_format=snap["scoring_format"])
    a_retrieved=_utc(a.retrieved_at);b_retrieved=_utc(b.retrieved_at)
    if a_retrieved!=b_retrieved:raise ValueError("paired player outcomes must come from the same retrieval timestamp")
    return record_start_sit_outcome(session,owner_id=owner_id,decision_id=decision_id,
        recommended_actual_points=ap["actual_points"],alternative_actual_points=bp["actual_points"],
        actual_source=a.provider,source_record_id=f"{a.source_record_id}|{b.source_record_id}",
        retrieved_at=a_retrieved,scored_at=scored_at)
