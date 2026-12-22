"""Division-game context from actual historical evidence, never blanket division assumptions."""
from dataclasses import dataclass
from datetime import datetime
@dataclass(frozen=True)
class DivisionHistory:
    team_id:str
    opponent_id:str
    games:int
    player_mean_points:float
    player_baseline_points:float
    source:str
    retrieved_at:datetime
    state:str="verified"
@dataclass(frozen=True)
class DivisionContext:
    sample_games:int
    historical_delta:float
    label:str
    explanatory_only:bool=True
def evaluate_division_context(history:DivisionHistory,*,as_of:datetime,min_games:int=3,max_age_days:int=3650)->DivisionContext:
    if as_of.tzinfo is None or history.retrieved_at.tzinfo is None:raise ValueError("timestamps must be timezone-aware")
    if history.state!="verified" or not history.source.strip() or history.retrieved_at>as_of or (as_of-history.retrieved_at).days>max_age_days:raise ValueError("division history is stale or unverified")
    if history.games<min_games:raise ValueError("division sample is too small")
    delta=history.player_mean_points-history.player_baseline_points
    return DivisionContext(history.games,round(delta,3),"positive historical split" if delta>1 else "negative historical split" if delta< -1 else "no material historical split")
