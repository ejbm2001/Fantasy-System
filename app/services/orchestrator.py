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

from app.services.flex_optimizer import LineupPlayer,LineupSlot,optimize_lineup
from app.services.trade_analyzer import TradeAsset,analyze_trade
from app.services.win_probability import TeamScoreDistribution,estimate_win_probability
from app.services.decision_value import DecisionOption,optimize_decision_value
from app.services.counterfactual import CounterfactualOutcome,compare_counterfactuals
from app.services.evidence_ensemble import EvidenceSignal,combine_evidence
from app.services.transaction_opportunity import OpportunitySignal,assess_transaction_opportunity

def orchestrate_flex_lineup(players:list[LineupPlayer],slots:list[LineupSlot],*,as_of:datetime)->dict:
    result=optimize_lineup(players,slots,as_of=as_of)
    return {"assignments":result.assignments,"bench":list(result.bench),
            "projected_points":result.projected_points,"flex_preservation_score":result.flex_preservation_score,
            "decision_eligible":False,"trace":["roster_truth","slot_eligibility","projection_rank","flex_preservation"]}

def orchestrate_trade(incoming:list[TradeAsset],outgoing:list[TradeAsset],*,league_id:str,configuration_hash:str,as_of:datetime)->dict:
    result=analyze_trade(incoming,outgoing,league_id=league_id,configuration_hash=configuration_hash,as_of=as_of)
    return {"incoming_value":result.incoming_value,"outgoing_value":result.outgoing_value,
            "net_value":result.net_value,"roster_fit":result.incoming_roster_fit,
            "recommendation":result.recommendation,"decision_eligible":False,
            "trace":["league_truth","asset_evidence","replacement_level","risk_adjustment"]}

def orchestrate_matchup_probability(home:TeamScoreDistribution,away:TeamScoreDistribution,*,as_of:datetime)->dict:
    result=estimate_win_probability(home,away,as_of=as_of)
    return {"win_probability":result.probability,"expected_margin":result.expected_margin,
            "margin_standard_deviation":result.margin_standard_deviation,
            "confidence_interval_80":result.confidence_interval_80,"calibrated":False,
            "decision_eligible":False,"trace":["team_score_distributions","uncertainty_envelope","normal_approximation"]}

def orchestrate_decision_value(options:list[DecisionOption])->dict:
    result=optimize_decision_value(options)
    return {"preferred_option":result.preferred_option,"values":result.values,"margin":result.margin,
            "decision_eligible":False,"explanation":result.explanation}

def orchestrate_counterfactual(outcomes:list[CounterfactualOutcome])->dict:
    result=compare_counterfactuals(outcomes)
    return {"expected_delta":result.expected_delta,"downside_probability":result.downside_probability,
            "worst_case_delta":result.worst_case_delta,"scenario_count":result.scenario_count,
            "decision_eligible":False}

def orchestrate_evidence_ensemble(signals:list[EvidenceSignal],*,as_of:datetime)->dict:
    result=combine_evidence(signals,as_of=as_of)
    return {"score":result.score,"coverage":result.coverage,"disagreement":result.disagreement,
            "status":result.status,"accepted":list(result.accepted),"excluded":list(result.excluded),
            "decision_eligible":False}

def orchestrate_transaction_opportunity(signals:list[OpportunitySignal],*,as_of:datetime)->dict:
    result=assess_transaction_opportunity(signals,as_of=as_of)
    return {"score":result.score,"band":result.band,"coverage":result.coverage,
            "verified_factors":list(result.verified_factors),"excluded_factors":list(result.excluded_factors),
            "decision_eligible":False}
