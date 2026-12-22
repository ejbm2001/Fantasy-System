"""Quality-weighted evidence aggregation with explicit coverage and disagreement."""
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from math import isfinite
@dataclass(frozen=True)
class EvidenceSignal:
    name:str
    value:float
    weight:float
    reliability:float
    source:str
    retrieved_at:datetime
    state:str="verified"
@dataclass(frozen=True)
class EnsembleResult:
    score:float|None
    coverage:float
    accepted:tuple[str,...]
    excluded:tuple[str,...]
    disagreement:float|None
    status:str
    decision_eligible:bool=False

def combine_evidence(signals:list[EvidenceSignal],*,as_of:datetime,max_age:timedelta=timedelta(hours=24),minimum_coverage:float=.75)->EnsembleResult:
    if as_of.tzinfo is None or as_of.utcoffset() is None:raise ValueError("as_of must be timezone-aware")
    if max_age.total_seconds()<=0 or not 0<minimum_coverage<=1:raise ValueError("invalid ensemble thresholds")
    names=set();accepted=[];excluded=[]
    for s in signals:
        if s.name in names:raise ValueError("duplicate evidence signal")
        names.add(s.name)
        if not s.source.strip() or s.weight<=0 or not isfinite(s.value) or not 0<=s.reliability<=1:raise ValueError("invalid evidence signal")
        stamp=s.retrieved_at
        if stamp.tzinfo is None or stamp.utcoffset() is None:raise ValueError("signal timestamp must be timezone-aware")
        age=as_of-stamp
        if s.state!="verified" or age<timedelta(0) or age>max_age:excluded.append(s.name)
        else:accepted.append(s)
    total=sum(s.weight for s in signals)
    used=sum(s.weight*s.reliability for s in accepted)
    coverage=used/total if total else 0.0
    denom=sum(s.weight*s.reliability for s in accepted)
    score=sum(s.value*s.weight*s.reliability for s in accepted)/denom if denom else None
    disagreement=(max(s.value for s in accepted)-min(s.value for s in accepted)) if len(accepted)>1 else 0.0 if accepted else None
    status="sufficient" if score is not None and coverage>=minimum_coverage else "insufficient_evidence"
    return EnsembleResult(round(score,5) if score is not None else None,round(coverage,5),tuple(s.name for s in accepted),tuple(excluded),round(disagreement,5) if disagreement is not None else None,status,False)
