"""Track public claims against outcomes and maintain source reliability evidence."""
from dataclasses import dataclass
from datetime import datetime
@dataclass(frozen=True)
class PublicClaim:
    source_id:str
    subject_id:str
    claim:str
    predicted_direction:int
    actual_direction:int|None
    source:str
    retrieved_at:datetime
    state:str="verified"
@dataclass(frozen=True)
class SourceReliability:
    source_id:str
    evaluated_claims:int
    directional_accuracy:float|None
    reliability_label:str
def score_source_reliability(claims:list[PublicClaim],*,as_of:datetime,max_age_days:int=365)->SourceReliability:
    if as_of.tzinfo is None:raise ValueError("as_of must be timezone-aware")
    if not claims:raise ValueError("claims are required")
    source_ids={c.source_id for c in claims}
    if len(source_ids)!=1:raise ValueError("one source must be evaluated at a time")
    evaluated=[]
    for c in claims:
        if c.state!="verified" or not c.source or c.retrieved_at.tzinfo is None or c.retrieved_at>as_of or (as_of-c.retrieved_at).days>max_age_days:continue
        if c.actual_direction in (-1,0,1) and c.predicted_direction in (-1,0,1):evaluated.append(c)
    accuracy=sum(c.predicted_direction==c.actual_direction for c in evaluated)/len(evaluated) if evaluated else None
    label="insufficient_sample" if len(evaluated)<10 else "reliable" if accuracy>=.7 else "mixed" if accuracy>=.5 else "low_reliability"
    return SourceReliability(next(iter(source_ids)),len(evaluated),round(accuracy,4) if accuracy is not None else None,label)
