"""Produce the top verified available waiver options per position for the requested week."""
from dataclasses import dataclass
from datetime import datetime
from app.services.waiver_ranker import WaiverCandidate,rank_waiver_candidates
@dataclass(frozen=True)
class WeeklyPriorityAdds:
    season:int
    week:int
    position_rankings:dict
    blocked_candidates:tuple[str,...]
    evidence_state:str
def build_weekly_priority_adds(candidates:list[WaiverCandidate],*,season:int,week:int,as_of:datetime,top_k:int=5)->WeeklyPriorityAdds:
    if season<2000 or not 1<=week<=22:raise ValueError("season or week is invalid")
    ranked=rank_waiver_candidates(candidates,as_of=as_of,top_k=top_k)
    accepted={r.player_id for rows in ranked.values() for r in rows}
    blocked=tuple(sorted(c.player_id for c in candidates if c.player_id not in accepted))
    return WeeklyPriorityAdds(season,week,{k:[{"player_id":x.player_id,"score":x.score,"rank":x.rank} for x in v] for k,v in ranked.items()},blocked,"verified_candidates_only")
