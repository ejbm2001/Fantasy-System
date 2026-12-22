from __future__ import annotations
"""League-verified scoring and deterministic start/sit comparison primitives."""
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import Enum
from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from app.services.projection_evidence import VerifiedPlayerProjection

class ScoringFormat(str, Enum):
    PPR="ppr"
    HALF_PPR="half_ppr"
    NON_PPR="non_ppr"
    CUSTOM="custom"

@dataclass(frozen=True)
class StartSitComparisonInput:
    league_id: str
    league_configuration_hash: str
    league_truth_verified: bool
    league_truth_retrieved_at: datetime
    scoring_format: ScoringFormat
    lineup_slot: str
    recommended_candidate: VerifiedPlayerProjection
    alternative_candidate: VerifiedPlayerProjection
    recommended_eligibility_verified: bool
    alternative_eligibility_verified: bool
    decision_gate_passed: bool
    lock_at: datetime
    recommended_kickoff_at: datetime
    alternative_kickoff_at: datetime

def compare_start_sit(payload: StartSitComparisonInput, *, now: datetime,
                      max_league_age: timedelta=timedelta(hours=24)) -> dict:
    if now.tzinfo is None or now.utcoffset() is None: raise ValueError("now must be timezone-aware")
    if not payload.league_truth_verified or not payload.recommended_eligibility_verified or not payload.alternative_eligibility_verified or not payload.decision_gate_passed:
        raise ValueError("league truth, eligibility, and evidence gates must pass")
    truth_time=payload.league_truth_retrieved_at
    if truth_time.tzinfo is None or truth_time.utcoffset() is None or truth_time>now or now-truth_time>max_league_age:
        raise ValueError("league truth is stale or invalid")
    if payload.recommended_candidate.scoring_format!=payload.scoring_format.value or payload.alternative_candidate.scoring_format!=payload.scoring_format.value:
        raise ValueError("candidate projections do not match league scoring format")
    for stamp in (payload.lock_at,payload.recommended_kickoff_at,payload.alternative_kickoff_at):
        if stamp.tzinfo is None or stamp.utcoffset() is None or stamp<=now: raise ValueError("lock and kickoff timestamps must be future and timezone-aware")
    if payload.lock_at>min(payload.recommended_kickoff_at,payload.alternative_kickoff_at):raise ValueError("lineup lock cannot occur after either candidate kickoff")
    a,b=payload.recommended_candidate,payload.alternative_candidate
    preferred=a.player_id if a.projected_points>b.projected_points else b.player_id if b.projected_points>a.projected_points else None
    return {"preferred_player_id":preferred,"recommended_projected_points":a.projected_points,
            "alternative_projected_points":b.projected_points,
            "projected_difference":round(a.projected_points-b.projected_points,4),
            "model_version":"dna-verified-projection-compare-v1",
            "decision_value":"projection_difference_only_not_team_win_probability",
            "probability_calibrated":False}

def analyze_start_sit_scenarios(payload, *, now: datetime) -> dict:
    from app.services.scenario_engine import analyze_start_sit_scenarios as analyze
    return analyze(payload,now=now)
