"""Normal-approximation matchup win probability; deliberately uncalibrated."""
from dataclasses import dataclass
from datetime import datetime
from math import erf,sqrt,isfinite
@dataclass(frozen=True)
class TeamScoreDistribution:
    team_id:str
    mean:float
    standard_deviation:float
    state:str
    source:str
    retrieved_at:datetime
@dataclass(frozen=True)
class WinProbabilityResult:
    probability:float|None
    expected_margin:float|None
    margin_standard_deviation:float|None
    confidence_interval_80:tuple[float,float]|None
    calibrated:bool=False
    decision_eligible:bool=False
    reason:str="heuristic normal approximation; calibration not established"

def estimate_win_probability(home:TeamScoreDistribution,away:TeamScoreDistribution,*,as_of:datetime,max_age_hours:int=24)->WinProbabilityResult:
    if as_of.tzinfo is None or as_of.utcoffset() is None:raise ValueError("as_of must be timezone-aware")
    for team in (home,away):
        if team.state!="verified" or not team.source.strip() or team.retrieved_at.tzinfo is None or team.retrieved_at.utcoffset() is None or team.retrieved_at>as_of or (as_of-team.retrieved_at).total_seconds()>max_age_hours*3600:
            raise ValueError("verified, sourced, non-future team distributions are required")
        if not isfinite(team.mean) or not isfinite(team.standard_deviation) or team.standard_deviation<=0:raise ValueError("score distributions are invalid")
    margin=home.mean-away.mean;sd=sqrt(home.standard_deviation**2+away.standard_deviation**2)
    p=.5*(1+erf(margin/(sd*sqrt(2))))
    low=.5*(1+erf((margin-1.2815515655*sd)/(sd*sqrt(2))))
    high=.5*(1+erf((margin+1.2815515655*sd)/(sd*sqrt(2))))
    return WinProbabilityResult(round(p,5),round(margin,3),round(sd,3),(round(low,5),round(high,5)))
