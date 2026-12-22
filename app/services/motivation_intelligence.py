"""Contract incentives and team motivation context; never assumes motivation guarantees output."""
from dataclasses import dataclass
from datetime import datetime
@dataclass(frozen=True)
class IncentiveEvidence:
    player_id:str
    incentive_type:str
    threshold_description:str
    current_progress:float|None
    target:float|None
    source:str
    retrieved_at:datetime
    state:str="verified"
@dataclass(frozen=True)
class MotivationAssessment:
    player_id:str
    incentive_proximity:float|None
    context:str
    performance_adjustment:None=None
def assess_contract_incentive(evidence:IncentiveEvidence,*,as_of:datetime,max_age_hours:int=168)->MotivationAssessment:
    if as_of.tzinfo is None or evidence.retrieved_at.tzinfo is None:raise ValueError("timestamps must be timezone-aware")
    if evidence.state!="verified" or not evidence.source.strip() or evidence.retrieved_at>as_of or (as_of-evidence.retrieved_at).total_seconds()>max_age_hours*3600:raise ValueError("incentive evidence is stale or unverified")
    proximity=None
    if evidence.current_progress is not None and evidence.target is not None:
        if evidence.target<=0:raise ValueError("incentive target must be positive")
        proximity=max(0,min(1,evidence.current_progress/evidence.target))
    return MotivationAssessment(evidence.player_id,proximity,"documented incentive context only; no assumed motivation or projection adjustment")
