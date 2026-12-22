"""Verified usage trend calculations for snaps, routes, targets, carries and touches."""
from dataclasses import dataclass
from datetime import datetime
@dataclass(frozen=True)
class UsageSnapshot:
    player_id:str
    week:int
    metrics:dict[str,float]
    source:str
    retrieved_at:datetime
    state:str="verified"
@dataclass(frozen=True)
class UsageTrend:
    player_id:str
    metric_deltas:dict[str,float]
    direction:str
    sample_weeks:tuple[int,int]
    evidence_source:str
def compare_usage_snapshots(older:UsageSnapshot,newer:UsageSnapshot,*,as_of:datetime,max_age_hours:int=240)->UsageTrend:
    if older.player_id!=newer.player_id or older.week>=newer.week:raise ValueError("usage snapshots must be same player in chronological order")
    if as_of.tzinfo is None or older.retrieved_at.tzinfo is None or newer.retrieved_at.tzinfo is None:raise ValueError("timestamps must be timezone-aware")
    for x in (older,newer):
        if x.state!="verified" or not x.source.strip() or x.retrieved_at>as_of or (as_of-x.retrieved_at).total_seconds()>max_age_hours*3600:raise ValueError("usage evidence is not fresh and verified")
    common=set(older.metrics)&set(newer.metrics)
    if not common:raise ValueError("usage snapshots have no comparable metrics")
    deltas={k:round(float(newer.metrics[k])-float(older.metrics[k]),3) for k in common}
    mean=sum(deltas.values())/len(deltas)
    return UsageTrend(older.player_id,deltas,"increasing" if mean>0 else "decreasing" if mean<0 else "stable",(older.week,newer.week),newer.source)
