"""Dependency-graph propagation of teammate availability risk; no automatic point changes."""
from dataclasses import dataclass
from datetime import datetime
@dataclass(frozen=True)
class DependencyEdge:
    affected_player_id:str
    dependency_weight:float
    replacement_quality:float
    source:str
    retrieved_at:datetime
    state:str="verified"
@dataclass(frozen=True)
class InjuryDominoAssessment:
    affected_player_id:str
    risk_score:float
    evidence_source:str
    adjustment_points:None=None
def propagate_injury_risk(edges:list[DependencyEdge],*,availability_severity:float,as_of:datetime,max_age_hours:int=24)->tuple[InjuryDominoAssessment,...]:
    if as_of.tzinfo is None or as_of.utcoffset() is None:raise ValueError("as_of must be timezone-aware")
    if not 0<=availability_severity<=1:raise ValueError("availability severity must be between zero and one")
    results=[]
    for e in edges:
        if e.retrieved_at.tzinfo is None or e.retrieved_at>as_of or (as_of-e.retrieved_at).total_seconds()>max_age_hours*3600 or e.state!="verified":continue
        if not e.source.strip() or not 0<=e.dependency_weight<=1 or not 0<=e.replacement_quality<=1:raise ValueError("dependency edge is invalid")
        score=availability_severity*e.dependency_weight*(1-e.replacement_quality)
        results.append(InjuryDominoAssessment(e.affected_player_id,round(score,5),e.source))
    return tuple(sorted(results,key=lambda x:x.risk_score,reverse=True))
