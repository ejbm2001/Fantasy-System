from datetime import UTC,datetime,timedelta
import pytest
from app.services.evidence_ensemble import EvidenceSignal,combine_evidence
from app.services.win_probability import TeamScoreDistribution,estimate_win_probability
from app.services.decision_value import DecisionOption,optimize_decision_value
from app.services.counterfactual import CounterfactualOutcome,compare_counterfactuals
from app.services.injury_domino import DependencyEdge,propagate_injury_risk
from app.services.usage_intelligence import UsageSnapshot,compare_usage_snapshots
from app.services.role_change import RoleSnapshot,detect_role_change
from app.services.offensive_line import LinemanStatus,assess_offensive_line
from app.services.weather_intelligence import WeatherSnapshot,evaluate_kicker_weather
from app.services.prediction_calibration import ProbabilityOutcome,calculate_calibration
from app.services.adaptive_learning import ModelEvaluation,evaluate_challenger
from app.services.coaching_scheme import CoachingSnapshot,assess_coaching_context
from app.services.defensive_matchup import DefensiveProfile,assess_defensive_matchup
from app.services.division_matchup import DivisionHistory,evaluate_division_context
from app.services.motivation_intelligence import IncentiveEvidence,assess_contract_incentive
from app.services.rookie_opportunity import RookieOpportunityEvidence,assess_rookie_opportunity
from app.services.hype_reality import PublicClaim,score_source_reliability
from app.services.opponent_strategy import OpponentNeed,AvailablePlayer,assess_blocking_add
from app.services.waiver_ranker import WaiverCandidate,rank_waiver_candidates
from app.services.team_cascade import TeamCascadeSignal,assess_team_cascade
from app.services.fatigue_schedule import ScheduleLoad,assess_fatigue
from app.services.preseason_storyline import StorylineObservation,evaluate_storyline
from app.services.event_anticipation import AnticipatedEvent,anticipate_events

NOW=datetime(2026,12,22,12,tzinfo=UTC)

def test_ensemble_uses_only_verified_fresh_evidence():
    items=[EvidenceSignal("a",.8,1,1,"s",NOW),EvidenceSignal("b",.2,1,1,"s",NOW,state="inferred")]
    r=combine_evidence(items,as_of=NOW,minimum_coverage=.4)
    assert r.score==.8 and r.coverage==.5 and r.excluded==("b",)

def test_win_probability_is_explicitly_uncalibrated():
    a=TeamScoreDistribution("a",110,12,"verified","feed",NOW)
    b=TeamScoreDistribution("b",100,12,"verified","feed",NOW)
    r=estimate_win_probability(a,b,as_of=NOW)
    assert .5<r.probability<1 and not r.calibrated and not r.decision_eligible

def test_decision_value_and_counterfactual():
    r=optimize_decision_value([DecisionOption("a",.6,.8,.1,"verified","s"),DecisionOption("b",.5,.6,.0,"verified","s")])
    assert r.preferred_option=="a" and not r.decision_eligible
    cf=compare_counterfactuals([CounterfactualOutcome("1",.5,10,12,"verified","s"),CounterfactualOutcome("2",.5,10,8,"verified","s")])
    assert cf.expected_delta==0 and cf.downside_probability==.5

def test_injury_domino_usage_role_and_line():
    edge=DependencyEdge("wr1",.8,.2,"depth",NOW)
    assert propagate_injury_risk([edge],availability_severity=1,as_of=NOW)[0].risk_score==.64
    old=UsageSnapshot("p",1,{"routes":20,"targets":4},"feed",NOW-timedelta(days=7))
    new=UsageSnapshot("p",2,{"routes":30,"targets":6},"feed",NOW)
    assert compare_usage_snapshots(old,new,as_of=NOW).direction=="increasing"
    role=detect_role_change(RoleSnapshot("p",2,False,20,10,"a",NOW-timedelta(days=7)),RoleSnapshot("p",1,True,50,30,"b",NOW),as_of=NOW)
    assert role.starter_change and role.confirmed
    line=assess_offensive_line([LinemanStatus("ol","LT",1,"OUT",.5,"feed",NOW)],as_of=NOW)
    assert line.unavailable_starters==1 and not line.decision_eligible

def test_weather_coaching_defense_and_division_context():
    weather=WeatherSnapshot("stadium",20,28,25,.2,"open","feed",NOW)
    assert evaluate_kicker_weather(weather,as_of=NOW).status=="caution"
    coaching=assess_coaching_context(CoachingSnapshot("t","coach",65,.58,27,"feed",NOW),as_of=NOW)
    assert coaching.neutral_pass_rate==.58
    matchup=assess_defensive_matchup(DefensiveProfile("opp","RB",25,18,8,"feed",NOW),as_of=NOW)
    assert matchup.matchup_label=="favorable"
    division=evaluate_division_context(DivisionHistory("t","opp",4,14,12,"feed",NOW),as_of=NOW)
    assert division.label=="positive historical split"

def test_motivation_rookie_and_hype_are_context_only():
    incentive=assess_contract_incentive(IncentiveEvidence("p","yards","reach 1000",900,1000,"feed",NOW),as_of=NOW)
    assert incentive.incentive_proximity==.9 and incentive.performance_adjustment is None
    rookie=assess_rookie_opportunity(RookieOpportunityEvidence("p","t",True,True,10,30,5,15,"feed",NOW),as_of=NOW)
    assert rookie.expanded_role
    claims=[PublicClaim("source","p",str(i),1,1,"feed",NOW) for i in range(10)]
    assert score_source_reliability(claims,as_of=NOW).reliability_label=="reliable"

def test_opponent_waiver_team_cascade_fatigue_storyline_and_events():
    block=assess_blocking_add(OpponentNeed("opp","RB",True,"roster",NOW),AvailablePlayer("p","RB",True,12,"pool",NOW),as_of=NOW)
    assert block.blocking_value==12
    ranks=rank_waiver_candidates([WaiverCandidate("p","RB",True,10,.8,.9,.7,"pool",NOW)],as_of=NOW)
    assert ranks["RB"][0].player_id=="p"
    cascade=assess_team_cascade([TeamCascadeSignal("qb","t","passing",.8,.2,"feed",NOW)],as_of=NOW)
    assert cascade[0].opportunity_score==.64
    fatigue=assess_fatigue(ScheduleLoad("p",20,10,3,1800,2,"feed",NOW),as_of=NOW)
    assert len(fatigue.fatigue_flags)==4
    story=evaluate_storyline(StorylineObservation("t","id","breakout",.2,.7,"feed",NOW),as_of=NOW)
    assert story.status=="confirmed_growth"
    events=anticipate_events([AnticipatedEvent("e","p","practice",NOW+timedelta(hours=3),"feed",NOW)],as_of=NOW)
    assert len(events)==1

def test_calibration_and_challenger_promotion_gate():
    items=[ProbabilityOutcome(str(i),.8,1,"verified","boxscore") for i in range(40)]
    assert calculate_calibration(items).brier_score==pytest.approx(.04)
    champ=ModelEvaluation("v1","2026-01-01","2026-12-01",250,"mae",10,True,True)
    challenger=ModelEvaluation("v2","2026-01-01","2026-12-01",250,"mae",9,True,True)
    assert evaluate_challenger(champ,challenger).promoted
