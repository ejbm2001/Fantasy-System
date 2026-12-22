"""Eliminated-team rookie and young-player opportunity monitoring."""
from dataclasses import dataclass
from datetime import datetime
@dataclass(frozen=True)
class RookieOpportunityEvidence:
    player_id:str
    team_id:str
    team_eliminated:bool
    rookie_or_young_player:bool
    snaps_before:float
    snaps_after:float
    routes_before:float
    routes_after:float
    source:str
    retrieved_at:datetime
    state:str="verified"
@dataclass(frozen=True)
class RookieOpportunityAssessment:
    player_id:str
    expanded_role:bool
    snap_delta:float
    route_delta:float
    evidence_source:str
    decision_eligible:bool=False
def assess_rookie_opportunity(e: RookieOpportunityEvidence,*,as_of:datetime,max_age_hours:int=72)->RookieOpportunityAssessment:
    if as_of.tzinfo is None or e.retrieved_at.tzinfo is None:raise ValueError("timestamps must be timezone-aware")
    if e.state!="verified" or not e.source.strip() or e.retrieved_at>as_of or (as_of-e.retrieved_at).total_seconds()>max_age_hours*3600:raise ValueError("rookie opportunity evidence is stale or unverified")
    if not e.team_eliminated or not e.rookie_or_young_player:raise ValueError("team elimination and rookie/young-player status must be verified")
    sd=e.snaps_after-e.snaps_before;rd=e.routes_after-e.routes_before
    return RookieOpportunityAssessment(e.player_id,sd>0 or rd>0,round(sd,3),round(rd,3),e.source)
