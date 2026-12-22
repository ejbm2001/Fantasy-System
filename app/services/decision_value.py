"""Decision-value comparison across verified win-probability and roster-utility inputs."""
from dataclasses import dataclass
from math import isfinite
@dataclass(frozen=True)
class DecisionOption:
    option_id:str
    win_probability:float
    roster_utility:float
    transaction_cost:float
    state:str
    source:str
@dataclass(frozen=True)
class DecisionValueResult:
    preferred_option:str|None
    values:dict[str,float]
    margin:float|None
    decision_eligible:bool=False
    explanation:str="exploratory utility comparison; probabilities require calibration"
def optimize_decision_value(options:list[DecisionOption],*,win_probability_weight:float=.8,roster_utility_weight:float=.2)->DecisionValueResult:
    if not options:raise ValueError("at least one decision option is required")
    if abs(win_probability_weight+roster_utility_weight-1)>1e-8 or min(win_probability_weight,roster_utility_weight)<0:raise ValueError("weights must be nonnegative and sum to one")
    values={}
    for o in options:
        if o.state!="verified" or not o.source.strip():raise ValueError("every option must be verified and sourced")
        if not 0<=o.win_probability<=1 or not all(isfinite(x) for x in (o.roster_utility,o.transaction_cost)):raise ValueError("option values are invalid")
        values[o.option_id]=win_probability_weight*o.win_probability+roster_utility_weight*o.roster_utility-o.transaction_cost
    ordered=sorted(values.items(),key=lambda x:x[1],reverse=True)
    return DecisionValueResult(ordered[0][0] if len(ordered)==1 or ordered[0][1]!=ordered[1][1] else None,values,round(ordered[0][1]-ordered[1][1],5) if len(ordered)>1 else None)
