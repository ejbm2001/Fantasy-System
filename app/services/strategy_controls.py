"""User strategy mode and explicit override audit primitives."""
from dataclasses import dataclass
from enum import Enum
class StrategyMode(str,Enum):
    CONSERVATIVE="conservative"
    BALANCED="balanced"
    AGGRESSIVE="aggressive"
@dataclass(frozen=True)
class StrategyWeights:
    risk_penalty:float
    floor_weight:float
    ceiling_weight:float
    required_evidence_coverage:float
def strategy_weights(mode:StrategyMode)->StrategyWeights:
    return {
      StrategyMode.CONSERVATIVE:StrategyWeights(.55,.75,.25,.95),
      StrategyMode.BALANCED:StrategyWeights(.35,.5,.5,.85),
      StrategyMode.AGGRESSIVE:StrategyWeights(.15,.25,.75,.75),
    }[mode]
@dataclass(frozen=True)
class UserOverride:
    actor_id:str
    decision_id:str
    reason:str
    authorized:bool
    created_at:str
    def audit_record(self)->dict:
        if not self.actor_id.strip() or not self.decision_id.strip() or not self.reason.strip() or not self.authorized:
            raise PermissionError("a named, authorized user and explicit override reason are required")
        return {"actor_id":self.actor_id,"decision_id":self.decision_id,"reason":self.reason,"created_at":self.created_at,"override":"user_authorized"}
