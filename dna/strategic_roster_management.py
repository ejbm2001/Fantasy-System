"""Opponent-aware strategic blocking and game-theory roster decisions."""
from __future__ import annotations
from dataclasses import asdict, dataclass
from typing import Literal

Availability = Literal["available", "rostered", "unknown"]
EvidenceStatus = Literal["verified", "estimated", "assumption", "unknown"]
MoveType = Literal["claim_for_own_value", "claim_to_block", "monitor", "hold_or_no_move"]

@dataclass(frozen=True)
class StrategicRosterOpportunity:
    league_id: str
    user_team_id: str
    opponent_team_id: str
    player_id: str
    player_name: str
    position: str
    availability: Availability
    opponent_need_status: EvidenceStatus
    opponent_need_confidence: float
    opponent_acquisition_probability: float
    user_roster_value: float
    opponent_denial_value: float
    roster_slot_cost: float
    drop_cost: float
    waiver_cost: float
    alternative_opportunity_cost: float
    roster_space_available: bool
    league_rules_verified: bool
    as_of: str
    source: str

    def validate(self) -> None:
        required = (self.league_id, self.user_team_id, self.opponent_team_id,
                    self.player_id, self.player_name, self.position, self.as_of, self.source)
        if any(not value.strip() for value in required):
            raise ValueError("League, team, player, position, timestamp and source are required.")
        if self.user_team_id == self.opponent_team_id:
            raise ValueError("Opponent team must differ from the user's team.")
        if self.availability not in ("available", "rostered", "unknown"):
            raise ValueError("Unsupported availability.")
        if self.opponent_need_status not in ("verified", "estimated", "assumption", "unknown"):
            raise ValueError("Unsupported opponent-need evidence status.")
        for name in ("opponent_need_confidence", "opponent_acquisition_probability"):
            if not 0 <= getattr(self, name) <= 1:
                raise ValueError(f"{name} must be between 0 and 1.")
        for name in ("user_roster_value", "opponent_denial_value", "roster_slot_cost",
                     "drop_cost", "waiver_cost", "alternative_opportunity_cost"):
            if getattr(self, name) < 0:
                raise ValueError(f"{name} cannot be negative.")

def assess_strategic_roster_opportunity(item: StrategicRosterOpportunity) -> dict:
    """Compare own-value, blocking, monitoring and no-move paths."""
    item.validate()
    direct_cost = (item.roster_slot_cost + item.drop_cost + item.waiver_cost
                   + item.alternative_opportunity_cost)
    expected_denial = (item.opponent_denial_value * item.opponent_acquisition_probability
                       * item.opponent_need_confidence)
    net_own_value = item.user_roster_value - direct_cost
    net_block_value = net_own_value + expected_denial
    verified_target = item.opponent_need_status == "verified"
    actionable = item.availability == "available" and item.roster_space_available and item.league_rules_verified
    if not actionable:
        decision: MoveType = "monitor" if item.availability == "unknown" else "hold_or_no_move"
        reason = "Availability, roster capacity, or league acquisition rules are not verified."
    elif net_own_value > 0:
        decision = "claim_for_own_value"
        reason = "The move has positive value to the user's roster even without blocking credit."
    elif (verified_target and item.opponent_acquisition_probability >= 0.65
          and net_block_value > 0 and expected_denial > direct_cost):
        decision = "claim_to_block"
        reason = "Verified opponent need and likely acquisition make denial benefit exceed move costs."
    elif item.opponent_need_status in ("estimated", "assumption", "unknown"):
        decision = "monitor"
        reason = "Opponent intent is not verified; monitor rather than spend roster or waiver resources."
    else:
        decision = "hold_or_no_move"
        reason = "Expected strategic benefit does not outweigh the move's costs."
    return {
        "league_id": item.league_id, "player_id": item.player_id,
        "player_name": item.player_name, "position": item.position,
        "decision": decision, "reason": reason,
        "net_own_roster_value": round(net_own_value, 4),
        "expected_opponent_denial_value": round(expected_denial, 4),
        "net_value_including_denial": round(net_block_value, 4),
        "total_move_cost": round(direct_cost, 4),
        "opponent_need_status": item.opponent_need_status,
        "opponent_need_confidence": item.opponent_need_confidence,
        "opponent_acquisition_probability": item.opponent_acquisition_probability,
        "assumptions_and_guardrails": [
            "Opponent acquisition probability and denial value are estimates unless independently verified.",
            "Blocking value never substitutes for the user's own roster cost calculation.",
            "A blocking-only claim requires verified opponent need and a high acquisition probability.",
            "Unknown or rostered availability cannot produce a claim recommendation.",
            "No transaction is executed; user authorization is required.",
        ],
        "evidence_as_of": item.as_of, "source": item.source,
        "alternatives_to_compare": ["claim_for_own_value", "claim_to_block", "alternative_target", "hold", "no_move"],
    }
