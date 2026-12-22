"""Material-change alerts with deduplication by evidence fingerprint."""
from dataclasses import dataclass
from datetime import datetime
@dataclass(frozen=True)
class DecisionState:
    decision_id:str
    evidence_fingerprint:str
    impact_score:float
    source:str
    retrieved_at:datetime
@dataclass(frozen=True)
class MaterialAlert:
    decision_id:str
    previous_fingerprint:str
    current_fingerprint:str
    impact_score:float
    message:str
def detect_material_change(previous:DecisionState,current:DecisionState,*,as_of:datetime,threshold:float=.2,max_age_hours:int=24)->MaterialAlert|None:
    if previous.decision_id!=current.decision_id:raise ValueError("decision identity mismatch")
    if as_of.tzinfo is None or any(x.retrieved_at.tzinfo is None or x.retrieved_at>as_of or (as_of-x.retrieved_at).total_seconds()>max_age_hours*3600 for x in (previous,current)):raise ValueError("alert evidence is stale or invalid")
    if not previous.source or not current.source or not 0<=threshold<=1:raise ValueError("alert provenance or threshold is invalid")
    delta=abs(current.impact_score-previous.impact_score)
    if current.evidence_fingerprint==previous.evidence_fingerprint or delta<threshold:return None
    return MaterialAlert(current.decision_id,previous.evidence_fingerprint,current.evidence_fingerprint,round(delta,4),"Decision evidence changed materially; prior recommendation must be re-evaluated.")
