"""Opponent-aware strategic roster decisions, including blocking acquisitions.

All numeric values are caller-supplied decision-value units, not fantasy points.
The engine never submits a transaction and fails closed when league facts are unknown.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Literal

EvidenceStatus = Literal["verified", "projected", "assumption", "unknown"]
Availability = Literal["available", "rostered", "unknown"]


def _parse_time(value: str, field: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError(f"{field} must include a timezone.")
    return parsed


@dataclass(frozen=True)
class StrategicRosterOpportunity:
    opportunity_id: str
    league_id: str
    user_team_id: str
    player_id: str
    player_name: str
    position: str
    availability: Availability
    target_opponent_team_id: str
    target_opponent_team_name: str
    opponent_need_score: float
    opponent_acquisition_probability: float
    player_value_to_user: float
    opponent_value_if_acquired: float
    roster_slot_cost: float
    waiver_cost: float
    alternative_opportunity_cost: float
    opponent_need_evidence_status: EvidenceStatus
    roster_capacity_verified: bool
    league_rules_verified: bool
    source: str
    as_of: str
    rationale: str

    def validate(self) -> None:
        required = (
            self.opportunity_id, self.league_id, self.user_team_id, self.player_id,
            self.player_name, self.position, self.target_opponent_team_id,
            self.target_opponent_team_name, self.source, self.rationale,
        )
        if any(not value.strip() for value in required):
            raise ValueError("Strategic opportunity identities, source and rationale are required.")
        if self.target_opponent_team_id == self.user_team_id:
            raise ValueError("Target opponent must be a different team.")
        if self.availability not in ("available", "rostered", "unknown"):
            raise ValueError("Unsupported player availability.")
        if self.opponent_need_evidence_status not in ("verified", "projected", "assumption", "unknown"):
            raise ValueError("Unsupported opponent-need evidence status.")
        _parse_time(self.as_of, "as_of")
        for name in ("opponent_need_score", "opponent_acquisition_probability"):
            value = getattr(self, name)
            if not 0 <= value <= 1:
                raise ValueError(f"{name} must be between 0 and 1.")
        for name in (
            "player_value_to_user", "opponent_value_if_acquired", "roster_slot_cost",
            "waiver_cost", "alternative_opportunity_cost",
        ):
            value = getattr(self, name)
            if value < 0:
                raise ValueError(f"{name} cannot be negative.")


def assess_strategic_roster_opportunity(opportunity: StrategicRosterOpportunity) -> dict:
    """Compare direct roster value and expected blocking value with all acquisition costs."""
    opportunity.validate()
    expected_opponent_denial = (
        opportunity.opponent_value_if_acquired
        * opportunity.opponent_need_score
        * opportunity.opponent_acquisition_probability
    )
    total_cost = (
        opportunity.roster_slot_cost
        + opportunity.waiver_cost
        + opportunity.alternative_opportunity_cost
    )
    net_decision_value = opportunity.player_value_to_user + expected_opponent_denial - total_cost

    hard_gaps = []
    if opportunity.availability != "available":
        hard_gaps.append("player_availability_not_confirmed_available")
    if not opportunity.roster_capacity_verified:
        hard_gaps.append("roster_capacity_not_verified")
    if not opportunity.league_rules_verified:
        hard_gaps.append("league_acquisition_rules_not_verified")

    blocking_only = opportunity.player_value_to_user <= 0
    blocking_evidence_ready = (
        opportunity.opponent_need_evidence_status == "verified"
        and opportunity.opponent_need_score >= 0.7
        and opportunity.opponent_acquisition_probability >= 0.7
    )
    if blocking_only and not blocking_evidence_ready:
        hard_gaps.append("blocking_only_move_lacks_strong_verified_opponent_need")

    if hard_gaps:
        status = "monitor_or_verify"
        action = "do_not_claim_until_gaps_resolved"
    elif net_decision_value > 0:
        status = "positive_strategic_value_for_human_review"
        action = "consider_claim"
    else:
        status = "negative_or_insufficient_strategic_value"
        action = "hold_or_choose_alternative"

    return {
        **asdict(opportunity),
        "expected_opponent_denial_value": round(expected_opponent_denial, 4),
        "total_acquisition_cost": round(total_cost, 4),
        "net_decision_value": round(net_decision_value, 4),
        "blocking_only_move": blocking_only,
        "assessment_status": status,
        "suggested_action": action,
        "gaps": hard_gaps,
        "guardrails": [
            "Opponent intent is a hypothesis unless directly supported by verified evidence.",
            "Blocking value is probability-weighted and never treated as guaranteed harm.",
            "A blocking-only acquisition requires strong verified opponent need and acquisition likelihood.",
            "Do not claim a player who is rostered or whose availability is unknown.",
            "Positive decision value is a human-review recommendation, not an automatic transaction.",
            "All costs and values are supplied estimates; they are not fantasy-point or win-probability outputs.",
        ],
    }
