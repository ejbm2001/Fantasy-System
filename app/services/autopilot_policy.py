"""Explicit, non-executing autopilot permission gate for lineup controls."""
from dataclasses import dataclass
from enum import Enum
class AutopilotMode(str,Enum):
    CONSERVATIVE="conservative"
    BALANCED="balanced"
    AGGRESSIVE="aggressive"
@dataclass(frozen=True)
class AutopilotRequest:
    action:str
    mode:AutopilotMode
    league_truth_verified:bool
    roster_fresh:bool
    player_eligibility_verified:bool
    decision_evidence_verified:bool
    user_authorized:bool
    provider_write_scope:bool
@dataclass(frozen=True)
class AutopilotPermission:
    permitted:bool
    execution_supported:bool
    reasons:tuple[str,...]
def evaluate_autopilot_permission(request:AutopilotRequest)->AutopilotPermission:
    allowed_actions={"flex_preservation","wrt_override"}
    reasons=[]
    if request.action not in allowed_actions:reasons.append("action is not supported by the current autopilot policy")
    if not request.league_truth_verified:reasons.append("league truth is not verified")
    if not request.roster_fresh:reasons.append("roster snapshot is stale")
    if not request.player_eligibility_verified:reasons.append("player eligibility is not verified")
    if not request.decision_evidence_verified:reasons.append("decision evidence gate did not pass")
    if not request.user_authorized:reasons.append("explicit user authorization is missing")
    if not request.provider_write_scope:reasons.append("provider write scope is not authorized")
    permitted=not reasons
    # The current product exposes policy only; no Yahoo lineup-write operation exists yet.
    return AutopilotPermission(permitted,False,tuple(reasons+([] if not permitted else ["policy permits this action, but provider write execution is not implemented"])))
