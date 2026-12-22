"""Opponent-aware blocking-add assessment from verified roster need and free-agent pool."""
from dataclasses import dataclass
from datetime import datetime
@dataclass(frozen=True)
class OpponentNeed:
    opponent_team_id:str
    position:str
    roster_gap:bool
    source:str
    retrieved_at:datetime
    state:str="verified"
@dataclass(frozen=True)
class AvailablePlayer:
    player_id:str
    position:str
    available:bool
    projected_value:float
    source:str
    retrieved_at:datetime
    state:str="verified"
@dataclass(frozen=True)
class BlockingAddAssessment:
    player_id:str
    opponent_team_id:str
    blocking_value:float
    reason:str
    decision_eligible:bool=False
def assess_blocking_add(need:OpponentNeed,candidate:AvailablePlayer,*,as_of:datetime,max_age_hours:int=1)->BlockingAddAssessment:
    if as_of.tzinfo is None or any(x.retrieved_at.tzinfo is None for x in (need,candidate)):raise ValueError("timestamps must be timezone-aware")
    for x in (need,candidate):
        if x.state!="verified" or not x.source or x.retrieved_at>as_of or (as_of-x.retrieved_at).total_seconds()>max_age_hours*3600:raise ValueError("opponent or availability evidence is stale")
    if not candidate.available or candidate.position!=need.position or not need.roster_gap:raise ValueError("verified opponent need and available matching player are required")
    return BlockingAddAssessment(candidate.player_id,need.opponent_team_id,max(0,candidate.projected_value),"Verified roster gap and available player; opportunity cost must be compared before acting")
