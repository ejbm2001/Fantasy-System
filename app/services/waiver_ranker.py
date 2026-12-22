"""Position-specific waiver candidate ranking from a verified available pool."""
from dataclasses import dataclass
from datetime import datetime
@dataclass(frozen=True)
class WaiverCandidate:
    player_id:str
    position:str
    available:bool
    projected_points:float
    role_score:float
    usage_score:float
    team_fit_score:float
    source:str
    retrieved_at:datetime
    state:str="verified"
@dataclass(frozen=True)
class WaiverRank:
    player_id:str
    position:str
    score:float
    rank:int
def rank_waiver_candidates(candidates:list[WaiverCandidate],*,as_of:datetime,top_k:int=5,max_age_hours:int=1)->dict[str,tuple[WaiverRank,...]]:
    if as_of.tzinfo is None or not 1<=top_k<=25:raise ValueError("invalid ranking parameters")
    groups={}
    for c in candidates:
        if c.state!="verified" or not c.source or c.retrieved_at.tzinfo is None or c.retrieved_at>as_of or (as_of-c.retrieved_at).total_seconds()>max_age_hours*3600:continue
        if not c.available:continue
        if any(not 0<=x<=1 for x in (c.role_score,c.usage_score,c.team_fit_score)):raise ValueError("waiver feature scores must be 0..1")
        score=.4*c.projected_points+.25*c.role_score*10+.2*c.usage_score*10+.15*c.team_fit_score*10
        groups.setdefault(c.position,[]).append((c,score))
    result={}
    for pos,items in groups.items():
        items.sort(key=lambda x:(-x[1],x[0].player_id))
        result[pos]=tuple(WaiverRank(c.player_id,pos,round(score,3),i+1) for i,(c,score) in enumerate(items[:top_k]))
    return result
