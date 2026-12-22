"""Role/depth-chart change detection requiring verified before/after evidence."""
from dataclasses import dataclass
from datetime import datetime
@dataclass(frozen=True)
class RoleSnapshot:
    player_id:str
    depth_rank:int
    starter:bool
    snaps:float
    routes:float
    source:str
    retrieved_at:datetime
    state:str="verified"
@dataclass(frozen=True)
class RoleChange:
    player_id:str
    prior_rank:int
    current_rank:int
    starter_change:bool
    snap_delta:float
    route_delta:float
    confirmed:bool
def detect_role_change(before:RoleSnapshot,after:RoleSnapshot,*,as_of:datetime,max_age_hours:int=168)->RoleChange:
    if before.player_id!=after.player_id or before.retrieved_at>=after.retrieved_at:raise ValueError("role snapshots must be same player in chronological order")
    if as_of.tzinfo is None or as_of.utcoffset() is None or any(x.tzinfo is None or x.utcoffset() is None or x>as_of for x in (before.retrieved_at,after.retrieved_at)):raise ValueError("role timestamps are invalid")
    if (as_of-after.retrieved_at).total_seconds()>max_age_hours*3600:raise ValueError("latest role evidence is stale")
    if before.state!="verified" or after.state!="verified" or not before.source or not after.source:raise ValueError("verified role snapshots are required")
    return RoleChange(after.player_id,before.depth_rank,after.depth_rank,before.starter!=after.starter,round(after.snaps-before.snaps,3),round(after.routes-before.routes,3),True)
