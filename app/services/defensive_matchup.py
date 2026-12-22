"""Opponent defensive tendency matchup scoring with evidence provenance."""
from dataclasses import dataclass
from datetime import datetime
@dataclass(frozen=True)
class DefensiveProfile:
    opponent_id:str
    position:str
    fantasy_points_allowed:float
    league_average:float
    sample_size:int
    source:str
    retrieved_at:datetime
    state:str="verified"
@dataclass(frozen=True)
class MatchupAssessment:
    opponent_id:str
    position:str
    points_allowed_delta:float
    matchup_label:str
    sample_size:int
    decision_eligible:bool=False
def assess_defensive_matchup(profile:DefensiveProfile,*,as_of:datetime,min_sample:int=4,max_age_hours:int=168)->MatchupAssessment:
    if as_of.tzinfo is None or profile.retrieved_at.tzinfo is None:raise ValueError("timestamps must be timezone-aware")
    if profile.state!="verified" or not profile.source.strip() or profile.retrieved_at>as_of or (as_of-profile.retrieved_at).total_seconds()>max_age_hours*3600:raise ValueError("defensive profile is stale or unverified")
    if profile.sample_size<min_sample or profile.league_average<=0:raise ValueError("defensive sample is insufficient")
    delta=profile.fantasy_points_allowed-profile.league_average
    return MatchupAssessment(profile.opponent_id,profile.position,round(delta,3),"favorable" if delta>=2 else "unfavorable" if delta<=-2 else "neutral",profile.sample_size)
