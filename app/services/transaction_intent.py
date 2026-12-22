"""Team urgency and transaction-intent classification from verified roster context."""
from dataclasses import dataclass
from datetime import datetime
@dataclass(frozen=True)
class TeamNeedEvidence:
    team_id:str
    position:str
    healthy_starters:int
    required_starters:int
    injured_starters:int
    games_remaining:int
    playoff_status:str
    source:str
    retrieved_at:datetime
    state:str="verified"
@dataclass(frozen=True)
class TransactionIntent:
    team_id:str
    position:str
    urgency_score:float
    urgency_band:str
    rationale:tuple[str,...]
def assess_transaction_intent(e:TeamNeedEvidence,*,as_of:datetime,max_age_hours:int=6)->TransactionIntent:
    if as_of.tzinfo is None or e.retrieved_at.tzinfo is None:raise ValueError("timestamps must be timezone-aware")
    if e.state!="verified" or not e.source or e.retrieved_at>as_of or (as_of-e.retrieved_at).total_seconds()>max_age_hours*3600:raise ValueError("team-need evidence is stale or unverified")
    if e.required_starters<1 or min(e.healthy_starters,e.injured_starters,e.games_remaining)<0:raise ValueError("team need metrics are invalid")
    shortage=max(0,e.required_starters-e.healthy_starters)/e.required_starters
    injury=min(1,e.injured_starters/e.required_starters)
    urgency=min(1,.55*shortage+.35*injury+(.1 if e.playoff_status=="in_contention" else 0))
    reasons=[]
    if shortage>0:reasons.append("verified starter shortage")
    if injury>0:reasons.append("verified injury concentration")
    if e.playoff_status=="in_contention":reasons.append("playoff leverage context")
    return TransactionIntent(e.team_id,e.position,round(urgency,4),"high" if urgency>=.65 else "moderate" if urgency>=.3 else "low",tuple(reasons))
