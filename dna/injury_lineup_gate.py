"""Mandatory safety boundary for injury-sensitive lineup proposals.

This adapter does not choose a start/sit action. It only decides whether an
upstream proposal may proceed to the downstream lineup-ranking stage.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from .injury_decision import InjuryDecisionAssessment


@dataclass(frozen=True)
class LineupProposal:
    player_name: str
    team: str
    proposed_action: Literal["start", "sit"]
    proposal_id: str


@dataclass(frozen=True)
class InjuryLineupGateResult:
    proposal_id: str
    player_name: str
    team: str
    status: Literal["eligible_for_downstream_ranking", "hold_for_review"]
    proposed_action: Literal["start", "sit"] | None
    reasons: tuple[str, ...]
    estimated_play_probability: float | None
    workload_fraction: float | None
    evidence_ids: tuple[str, ...]


def gate_lineup_proposal(
    proposal: LineupProposal,
    assessment: InjuryDecisionAssessment,
) -> InjuryLineupGateResult:
    """Require identity, fresh evidence, explicit clearance and workload.

    Passing this gate is not a start/sit recommendation. It only permits the
    separate matchup/roster optimizer to consider the proposal. No probability
    threshold or workload assumption is invented here.
    """
    reasons: list[str] = []
    if proposal.player_name.casefold() != assessment.player_name.casefold():
        reasons.append("proposal player does not match injury assessment")
    if proposal.team.casefold() != assessment.team.casefold():
        reasons.append("proposal team does not match injury assessment")
    if assessment.evidence_gate != "pass":
        reasons.append("injury/coaching/standings evidence gate did not pass")
    if assessment.availability.medical_gate != "cleared":
        reasons.append("explicit medical clearance is not present")
    if assessment.availability.estimated_play_probability is None:
        reasons.append("evidence-backed availability estimate is unavailable")
    if assessment.workload_fraction is None:
        reasons.append("expected workload is unknown")

    passed = not reasons
    return InjuryLineupGateResult(
        proposal_id=proposal.proposal_id,
        player_name=proposal.player_name,
        team=proposal.team,
        status="eligible_for_downstream_ranking" if passed else "hold_for_review",
        proposed_action=proposal.proposed_action if passed else None,
        reasons=tuple(reasons),
        estimated_play_probability=(
            assessment.availability.estimated_play_probability if passed else None
        ),
        workload_fraction=assessment.workload_fraction if passed else None,
        evidence_ids=assessment.source_evidence_ids,
    )
