"""Opponent roster strength-change monitor and counter-scenario flags."""
from dataclasses import dataclass
from datetime import datetime
@dataclass(frozen=True)
class OpponentProjectionSnapshot:
    opponent_team_id:str
    player_id:str
    projected_points:float
    source:str
    retrieved_at:datetime
    state:str="verified"
@dataclass(frozen=True)
class OpponentSurge:
    opponent_team_id:str
    prior_total:float
    current_total:float
    surge_points:float
    affected_players:tuple[str,...]
    counter_required:bool
def detect_opponent_surge(previous:list[OpponentProjectionSnapshot],current:list[OpponentProjectionSnapshot],*,as_of:datetime,threshold_points:float=8,max_age_hours:int=24)->OpponentSurge:
    if as_of.tzinfo is None or as_of.utcoffset() is None:raise ValueError("as_of must be timezone-aware")
    if not previous or not current:raise ValueError("both opponent snapshots are required")
    team_ids={x.opponent_team_id for x in previous+current}
    if len(team_ids)!=1:raise ValueError("opponent snapshots must be from one team")
    def totals(rows):
        out={}
        for x in rows:
            if x.state!="verified" or not x.source or x.retrieved_at.tzinfo is None or x.retrieved_at>as_of or (as_of-x.retrieved_at).total_seconds()>max_age_hours*3600:raise ValueError("opponent evidence is stale or unverified")
            out[x.player_id]=float(x.projected_points)
        return out
    old,new=totals(previous),totals(current)
    old_total=sum(old.values());new_total=sum(new.values())
    changed=tuple(sorted(pid for pid,value in new.items() if value-old.get(pid,0)>=1))
    delta=new_total-old_total
    return OpponentSurge(next(iter(team_ids)),round(old_total,3),round(new_total,3),round(delta,3),changed,delta>=threshold_points)
