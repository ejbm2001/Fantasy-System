"""Transparent projection-envelope scenario analysis; probabilities are not calibrated."""
from dataclasses import dataclass
from datetime import datetime
from typing import Any

@dataclass(frozen=True)
class ScenarioDecisionInput:
    league_id: str
    league_configuration_hash: str
    league_truth_verified: bool
    league_truth_retrieved_at: datetime
    scoring_format: str
    lineup_slot: str
    recommended_player_id: str
    alternative_player_id: str
    recommended_eligibility_verified: bool
    alternative_eligibility_verified: bool
    evidence_gate_passed: bool
    candidate_evidence: list[Any]
    pair_scenarios: list[dict]
    lock_at: datetime
    recommended_kickoff_at: datetime
    alternative_kickoff_at: datetime

def build_projection_uncertainty_scenarios(*, recommended_player_id: str,
        recommended_points: float, recommended_standard_deviation: float,
        alternative_player_id: str, alternative_points: float,
        alternative_standard_deviation: float) -> list[dict]:
    values=(recommended_points,recommended_standard_deviation,alternative_points,alternative_standard_deviation)
    if any(not isinstance(v,(int,float)) or isinstance(v,bool) for v in values):
        raise ValueError("projection scenario values must be numeric")
    if min(recommended_standard_deviation,alternative_standard_deviation)<0:
        raise ValueError("standard deviations cannot be negative")
    return [
      {"recommended":recommended_points-recommended_standard_deviation,"alternative":alternative_points-alternative_standard_deviation,"weight":0.25},
      {"recommended":recommended_points-recommended_standard_deviation,"alternative":alternative_points+alternative_standard_deviation,"weight":0.25},
      {"recommended":recommended_points+recommended_standard_deviation,"alternative":alternative_points-alternative_standard_deviation,"weight":0.25},
      {"recommended":recommended_points+recommended_standard_deviation,"alternative":alternative_points+alternative_standard_deviation,"weight":0.25},
    ]

def analyze_start_sit_scenarios(payload: ScenarioDecisionInput, *, now: datetime) -> dict:
    if now.tzinfo is None or now.utcoffset() is None: raise ValueError("now must be timezone-aware")
    if not payload.league_truth_verified or not payload.recommended_eligibility_verified or not payload.alternative_eligibility_verified or not payload.evidence_gate_passed:
        raise ValueError("scenario gate is not satisfied")
    if payload.league_truth_retrieved_at.tzinfo is None or payload.league_truth_retrieved_at>now:
        raise ValueError("league truth timestamp is invalid")
    if payload.lock_at<=now or payload.recommended_kickoff_at<=now or payload.alternative_kickoff_at<=now:
        raise ValueError("lineup lock and kickoffs must be in the future")
    if not payload.pair_scenarios: raise ValueError("scenario set is empty")
    wins=sum(x["weight"] for x in payload.pair_scenarios if x["recommended"]>x["alternative"])
    losses=sum(x["weight"] for x in payload.pair_scenarios if x["recommended"]<x["alternative"])
    preferred=(payload.recommended_player_id if wins>losses else
               payload.alternative_player_id if losses>wins else None)
    return {"preferred_player_id":preferred,"scenario_count":len(payload.pair_scenarios),
            "recommended_advantage_weight":round(wins,4),"alternative_advantage_weight":round(losses,4),
            "probabilities_calibrated":False,"team_win_probability":None,
            "method":"bounded_projection_envelope_not_calibrated_probability"}
