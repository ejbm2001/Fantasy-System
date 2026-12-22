"""Append-only correction ledger; original prediction outcomes are never overwritten."""
import hashlib,json,math
from datetime import datetime
from sqlalchemy import event,select
from sqlalchemy.orm import Session
from app.db.predictions import PredictionCorrectionRow,PredictionOutcomeRow,PredictionRow

def effective_actual_value(session:Session,*,outcome:PredictionOutcomeRow)->float:
    correction=session.scalar(select(PredictionCorrectionRow).where(PredictionCorrectionRow.outcome_id==outcome.id).order_by(PredictionCorrectionRow.corrected_at.desc()))
    return float(correction.corrected_value if correction else outcome.actual_value)

def record_prediction_correction(session:Session,*,owner_id:str,outcome_id:str,
        corrected_value:float,correction_reason:str,actual_source:str,
        source_record_id:str,corrected_at:datetime)->PredictionCorrectionRow:
    outcome=session.scalar(select(PredictionOutcomeRow).join(PredictionRow,PredictionRow.id==PredictionOutcomeRow.prediction_id).where(PredictionOutcomeRow.id==outcome_id,PredictionRow.owner_id==owner_id))
    if outcome is None:raise LookupError("prediction outcome not found for authenticated tenant")
    if not math.isfinite(float(corrected_value)):raise ValueError("corrected outcome must be finite")
    if not correction_reason.strip() or not actual_source.strip() or not source_record_id.strip():raise ValueError("correction reason and provenance are required")
    if corrected_at.tzinfo is None or corrected_at.utcoffset() is None:raise ValueError("corrected_at must be timezone-aware")
    current=effective_actual_value(session,outcome=outcome)
    payload={"outcome_id":outcome_id,"owner_id":owner_id,"previous_value":current,
        "corrected_value":float(corrected_value),"reason":correction_reason,
        "source":actual_source,"source_record_id":source_record_id,"corrected_at":corrected_at.isoformat()}
    digest=hashlib.sha256(json.dumps(payload,sort_keys=True,separators=(",",":")).encode()).hexdigest()
    row=PredictionCorrectionRow(outcome_id=outcome_id,owner_id=owner_id,previous_value=current,
        corrected_value=float(corrected_value),correction_reason=correction_reason,
        actual_source=actual_source,source_record_id=source_record_id,
        correction_digest=digest,corrected_at=corrected_at)
    session.add(row);session.flush();return row

@event.listens_for(PredictionCorrectionRow,"before_update")
@event.listens_for(PredictionCorrectionRow,"before_delete")
def _immutable(mapper,connection,target):raise ValueError("prediction corrections are append-only")
