"""Offensive-line continuity and replacement-quality assessment."""
from dataclasses import dataclass
from datetime import datetime
@dataclass(frozen=True)
class LinemanStatus:
    player_id:str
    position:str
    starter_weight:float
    availability:str
    replacement_quality:float
    source:str
    retrieved_at:datetime
    state:str="verified"
@dataclass(frozen=True)
class OffensiveLineAssessment:
    continuity_score:float
    unavailable_starters:int
    pressure_risk_band:str
    evidence_coverage:float
    decision_eligible:bool=False
def assess_offensive_line(players:list[LinemanStatus],*,as_of:datetime,max_age_hours:int=24)->OffensiveLineAssessment:
    if as_of.tzinfo is None:raise ValueError("as_of must be timezone-aware")
    if not players:raise ValueError("offensive-line evidence is required")
    valid=[p for p in players if p.state=="verified" and p.source and p.retrieved_at.tzinfo is not None and p.retrieved_at<=as_of and (as_of-p.retrieved_at).total_seconds()<=max_age_hours*3600]
    total=sum(p.starter_weight for p in players)
    if total<=0:raise ValueError("starter weights must sum positive")
    retained=0;out=0
    for p in valid:
        if not 0<=p.starter_weight<=1 or not 0<=p.replacement_quality<=1:raise ValueError("line weights are invalid")
        if p.availability.upper() in {"OUT","DOUBTFUL"}:out+=1;retained+=p.starter_weight*p.replacement_quality
        else:retained+=p.starter_weight
    score=retained/total
    coverage=sum(p.starter_weight for p in valid)/total
    band="unknown" if coverage<.6 else "high" if score<.55 else "moderate" if score<.8 else "low"
    return OffensiveLineAssessment(round(score,4),out,band,round(coverage,4))
