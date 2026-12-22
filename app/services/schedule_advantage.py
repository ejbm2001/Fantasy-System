"""Evidence-backed remaining-schedule advantage for fantasy playoff planning."""
from dataclasses import dataclass
from datetime import datetime
@dataclass(frozen=True)
class ScheduleMatchup:
    player_id:str
    week:int
    opponent_id:str
    opponent_rank_by_position:float
    bye:bool
    source:str
    retrieved_at:datetime
    state:str="verified"
@dataclass(frozen=True)
class ScheduleAssessment:
    player_id:str
    games_available:int
    bye_weeks:tuple[int,...]
    mean_opponent_rank:float|None
    schedule_label:str
    decision_eligible:bool=False
def assess_remaining_schedule(matchups:list[ScheduleMatchup],*,as_of:datetime,max_age_hours:int=168)->ScheduleAssessment:
    if not matchups:raise ValueError("schedule evidence is required")
    player=matchups[0].player_id
    if any(x.player_id!=player for x in matchups):raise ValueError("schedule rows must belong to one player")
    valid=[]
    for x in matchups:
        if x.state!="verified" or not x.source or x.retrieved_at.tzinfo is None or x.retrieved_at>as_of or (as_of-x.retrieved_at).total_seconds()>max_age_hours*3600:raise ValueError("schedule evidence is stale or unverified")
        valid.append(x)
    byes=tuple(sorted(x.week for x in valid if x.bye))
    games=[x.opponent_rank_by_position for x in valid if not x.bye]
    mean=sum(games)/len(games) if games else None
    label="favorable" if mean is not None and mean>=20 else "difficult" if mean is not None and mean<=10 else "neutral" if mean is not None else "no_games"
    return ScheduleAssessment(player,len(games),byes,round(mean,3) if mean is not None else None,label)
