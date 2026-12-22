"""Evidence-backed coaching and scheme context; descriptive until outcome-calibrated."""
from dataclasses import dataclass
from datetime import datetime
@dataclass(frozen=True)
class CoachingSnapshot:
    team_id:str
    play_caller:str
    plays_per_game:float
    neutral_pass_rate:float
    pace_seconds:float
    source:str
    retrieved_at:datetime
    state:str="verified"
@dataclass(frozen=True)
class CoachingContext:
    team_id:str
    play_caller:str
    pace:float
    neutral_pass_rate:float
    sample_source:str
def assess_coaching_context(snapshot:CoachingSnapshot,*,as_of:datetime,max_age_hours:int=168)->CoachingContext:
    if as_of.tzinfo is None or snapshot.retrieved_at.tzinfo is None:raise ValueError("timestamps must be timezone-aware")
    if snapshot.state!="verified" or not snapshot.source.strip() or snapshot.retrieved_at>as_of or (as_of-snapshot.retrieved_at).total_seconds()>max_age_hours*3600:raise ValueError("coaching evidence is stale or unverified")
    if not 0<=snapshot.neutral_pass_rate<=1 or snapshot.plays_per_game<=0 or snapshot.pace_seconds<=0:raise ValueError("coaching metrics are invalid")
    return CoachingContext(snapshot.team_id,snapshot.play_caller,snapshot.plays_per_game,snapshot.neutral_pass_rate,snapshot.source)
