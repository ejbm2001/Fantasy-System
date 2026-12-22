"""Workload, rest, travel and schedule-context flags from verified samples."""
from dataclasses import dataclass
from datetime import datetime
@dataclass(frozen=True)
class ScheduleLoad:
    player_id:str
    recent_touches:float
    prior_touches:float
    rest_days:int
    travel_miles:float
    timezone_changes:int
    source:str
    retrieved_at:datetime
    state:str="verified"
@dataclass(frozen=True)
class FatigueAssessment:
    player_id:str
    workload_change:float
    fatigue_flags:tuple[str,...]
    explanatory_only:bool=True
def assess_fatigue(load:ScheduleLoad,*,as_of:datetime,max_age_hours:int=168)->FatigueAssessment:
    if as_of.tzinfo is None or load.retrieved_at.tzinfo is None:raise ValueError("timestamps must be timezone-aware")
    if load.state!="verified" or not load.source or load.retrieved_at>as_of or (as_of-load.retrieved_at).total_seconds()>max_age_hours*3600:raise ValueError("schedule load evidence is stale or unverified")
    if min(load.recent_touches,load.prior_touches,load.travel_miles,load.timezone_changes)<0:raise ValueError("schedule metrics cannot be negative")
    delta=load.recent_touches-load.prior_touches;flags=[]
    if load.prior_touches>0 and delta/load.prior_touches>=.25:flags.append("workload_increase_25_percent")
    if load.rest_days<=3:flags.append("short_rest")
    if load.travel_miles>=1500:flags.append("long_travel")
    if load.timezone_changes>=2:flags.append("multiple_timezone_changes")
    return FatigueAssessment(load.player_id,round(delta,3),tuple(flags))
