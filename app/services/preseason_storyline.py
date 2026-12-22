"""Track preseason narratives against later verified role and usage evidence."""
from dataclasses import dataclass
from datetime import datetime
@dataclass(frozen=True)
class StorylineObservation:
    team_id:str
    storyline_id:str
    claim:str
    preseason_value:float
    current_value:float
    source:str
    retrieved_at:datetime
    state:str="verified"
@dataclass(frozen=True)
class StorylineStatus:
    team_id:str
    storyline_id:str
    change:float
    status:str
    evidence_source:str
def evaluate_storyline(obs:StorylineObservation,*,as_of:datetime,max_age_days:int=30)->StorylineStatus:
    if as_of.tzinfo is None or obs.retrieved_at.tzinfo is None:raise ValueError("timestamps must be timezone-aware")
    if obs.state!="verified" or not obs.source or obs.retrieved_at>as_of or (as_of-obs.retrieved_at).days>max_age_days:raise ValueError("storyline evidence is stale or unverified")
    change=obs.current_value-obs.preseason_value
    return StorylineStatus(obs.team_id,obs.storyline_id,round(change,4),"confirmed_growth" if change>=.2 else "storyline_faded" if change<=-.2 else "unchanged",obs.source)
