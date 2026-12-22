"""D.N.A. decision orchestration boundary for start/sit comparison and scenarios."""
from datetime import datetime
from app.services.decision_engine import StartSitComparisonInput,compare_start_sit
from app.services.scenario_engine import ScenarioDecisionInput,analyze_start_sit_scenarios

def orchestrate_start_sit_comparison(payload:StartSitComparisonInput,*,now:datetime)->dict:
    # Recheck every upstream gate at the orchestration boundary; no client values are trusted.
    if not payload.league_truth_verified:raise ValueError("orchestrator blocked: league truth is not verified")
    if not payload.recommended_eligibility_verified or not payload.alternative_eligibility_verified:raise ValueError("orchestrator blocked: roster eligibility is not verified")
    if not payload.decision_gate_passed:raise ValueError("orchestrator blocked: player evidence gate did not pass")
    result=compare_start_sit(payload,now=now)
    result["orchestration_trace"]=[
        {"module":"league_truth","status":"verified"},
        {"module":"roster_eligibility","status":"verified"},
        {"module":"player_evidence_gate","status":"passed"},
        {"module":"projection_comparison","status":"executed"},
    ]
    result["decision_eligible_for_human_review"]=result["preferred_player_id"] is not None
    return result

def orchestrate_scenarios(payload:ScenarioDecisionInput,*,now:datetime)->dict:
    if not payload.league_truth_verified or not payload.evidence_gate_passed:raise ValueError("orchestrator blocked scenario analysis")
    result=analyze_start_sit_scenarios(payload,now=now)
    result["orchestration_trace"]=[
        {"module":"scenario_inputs","status":"verified"},
        {"module":"projection_envelope","status":"generated"},
        {"module":"probability_calibration","status":"not_calibrated"},
    ]
    return result
