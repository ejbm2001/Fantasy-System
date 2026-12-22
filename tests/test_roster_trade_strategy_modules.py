from datetime import UTC,datetime
import pytest
from app.services.flex_optimizer import LineupPlayer,LineupSlot,optimize_lineup
from app.services.trade_analyzer import TradeAsset,analyze_trade
from app.services.strategy_controls import StrategyMode,strategy_weights,UserOverride
from app.services.alert_engine import DecisionState,detect_material_change
from app.services.provider_resilience import CircuitBreaker,CircuitState,retry_delay_seconds
from app.services.transaction_intent import TeamNeedEvidence,assess_transaction_intent
from app.services.opponent_transactions import RosterTransaction,detect_rival_transactions
NOW=datetime(2026,12,22,12,tzinfo=UTC)

def test_flex_optimizer_assigns_legal_lineup_and_preserves_flex():
    players=[LineupPlayer("rb",("RB",),15,"feed",NOW),LineupPlayer("wr",("WR",),16,"feed",NOW),LineupPlayer("multi",("RB","WR"),17,"feed",NOW)]
    slots=[LineupSlot("RB1",("RB",)),LineupSlot("WR1",("WR",)),LineupSlot("FLEX",("RB","WR"))]
    result=optimize_lineup(players,slots,as_of=NOW)
    assert len(set(result.assignments.values()))==3
    assert result.assignments["FLEX"]=="multi"
    assert result.projected_points==48

def test_trade_analyzer_and_strategy_controls():
    incoming=[TradeAsset("a","RB",20,8,1,2,"feed",NOW)]
    outgoing=[TradeAsset("b","WR",15,7,0,1,"feed",NOW)]
    result=analyze_trade(incoming,outgoing,league_id="l",configuration_hash="a"*64,as_of=NOW)
    assert result.net_value==4 and not result.decision_eligible
    assert strategy_weights(StrategyMode.CONSERVATIVE).required_evidence_coverage>.9
    with pytest.raises(PermissionError):
        UserOverride("u","d","",False,NOW.isoformat()).audit_record()

def test_alerts_and_provider_circuit_breaker():
    old=DecisionState("d","a",.1,"feed",NOW)
    new=DecisionState("d","b",.5,"feed",NOW)
    assert detect_material_change(old,new,as_of=NOW).impact_score==.4
    cb=CircuitBreaker(failure_threshold=2,reset_after_seconds=30)
    cb.record_failure(1);cb.record_failure(2)
    assert cb.state==CircuitState.OPEN and not cb.allow_request(10)
    assert cb.allow_request(40) and cb.state==CircuitState.HALF_OPEN
    cb.record_success();assert cb.state==CircuitState.CLOSED
    assert retry_delay_seconds(3)==8

def test_transaction_intent_and_rival_transaction_monitoring():
    intent=assess_transaction_intent(TeamNeedEvidence("t","RB",1,2,1,3,"in_contention","league",NOW),as_of=NOW)
    assert intent.urgency_band=="moderate"
    severe=assess_transaction_intent(TeamNeedEvidence("t","RB",0,2,2,3,"in_contention","league",NOW),as_of=NOW)
    assert severe.urgency_band=="high"
    before=[RosterTransaction("opp","p","hold","RB","yahoo",NOW)]
    after=[RosterTransaction("opp","p","drop","RB","yahoo",NOW)]
    assert detect_rival_transactions(before,after,as_of=NOW)[0].action=="drop"
