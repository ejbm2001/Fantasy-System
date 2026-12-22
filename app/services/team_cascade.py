"""Map verified player-role shocks to team-level opportunity indicators."""
from dataclasses import dataclass
from datetime import datetime
@dataclass(frozen=True)
class TeamCascadeSignal:
    player_id:str
    team_id:str
    affected_unit:str
    opportunity_weight:float
    replacement_quality:float
    source:str
    retrieved_at:datetime
    state:str="verified"
@dataclass(frozen=True)
class TeamCascadeAssessment:
    team_id:str
    affected_unit:str
    opportunity_score:float
    contributing_players:tuple[str,...]
    decision_eligible:bool=False
def assess_team_cascade(signals:list[TeamCascadeSignal],*,as_of:datetime,max_age_hours:int=24)->tuple[TeamCascadeAssessment,...]:
    if as_of.tzinfo is None:raise ValueError("as_of must be timezone-aware")
    groups={}
    for s in signals:
        if s.state!="verified" or not s.source or s.retrieved_at.tzinfo is None or s.retrieved_at>as_of or (as_of-s.retrieved_at).total_seconds()>max_age_hours*3600:continue
        if not 0<=s.opportunity_weight<=1 or not 0<=s.replacement_quality<=1:raise ValueError("cascade weights must be 0..1")
        groups.setdefault((s.team_id,s.affected_unit),[]).append(s)
    return tuple(TeamCascadeAssessment(team,unit,round(sum(x.opportunity_weight*(1-x.replacement_quality) for x in vals),4),tuple(x.player_id for x in vals)) for (team,unit),vals in sorted(groups.items()))
