"""Brier score and reliability-bin reporting for verified probabilistic predictions."""
from dataclasses import dataclass
@dataclass(frozen=True)
class ProbabilityOutcome:
    prediction_id:str
    probability:float
    actual_outcome:int
    state:str
    source:str
@dataclass(frozen=True)
class CalibrationReport:
    sample_size:int
    brier_score:float|None
    bins:tuple[dict,...]
    warning:str
def calculate_calibration(outcomes:list[ProbabilityOutcome],*,minimum_sample:int=30,bucket_count:int=10)->CalibrationReport:
    if bucket_count<2 or minimum_sample<1:raise ValueError("calibration parameters are invalid")
    valid=[]
    for x in outcomes:
        if x.state!="verified" or not x.source:continue
        if not 0<=x.probability<=1 or x.actual_outcome not in (0,1):raise ValueError("probability outcome is invalid")
        valid.append(x)
    if len({x.prediction_id for x in valid})!=len(valid):raise ValueError("prediction IDs must be unique")
    brier=sum((x.probability-x.actual_outcome)**2 for x in valid)/len(valid) if valid else None
    bins=[]
    for i in range(bucket_count):
        lo=i/bucket_count;hi=(i+1)/bucket_count
        subset=[x for x in valid if lo<=x.probability<(hi if i<bucket_count-1 else hi+1e-9)]
        bins.append({"lower":lo,"upper":hi,"count":len(subset),"mean_probability":sum(x.probability for x in subset)/len(subset) if subset else None,"observed_rate":sum(x.actual_outcome for x in subset)/len(subset) if subset else None})
    warning="calibration sample is below minimum; descriptive only" if len(valid)<minimum_sample else "held-out evaluation still required before model promotion"
    return CalibrationReport(len(valid),round(brier,5) if brier is not None else None,tuple(bins),warning)
