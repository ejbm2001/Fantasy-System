"""Detect worsening forecast error against a predeclared baseline window."""
from dataclasses import dataclass
@dataclass(frozen=True)
class DriftReport:
    baseline_mae:float
    recent_mae:float
    relative_change:float
    drift_detected:bool
    action:str
def detect_prediction_drift(baseline_errors:list[float],recent_errors:list[float],*,minimum_samples:int=30,threshold:float=.2)->DriftReport:
    if min(len(baseline_errors),len(recent_errors))<minimum_samples:raise ValueError("drift windows are below minimum sample size")
    if not 0<threshold<2:raise ValueError("drift threshold is invalid")
    if any(x<0 or not isinstance(x,(int,float)) for x in baseline_errors+recent_errors):raise ValueError("absolute errors must be nonnegative numbers")
    baseline=sum(baseline_errors)/len(baseline_errors);recent=sum(recent_errors)/len(recent_errors)
    change=(recent-baseline)/baseline if baseline else (float("inf") if recent>0 else 0.0)
    drift=change>=threshold
    return DriftReport(round(baseline,4),round(recent,4),round(change,4) if change!=float("inf") else change,drift,"freeze challenger promotion and investigate drift" if drift else "continue monitoring")
