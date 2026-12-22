from datetime import UTC, datetime, timedelta
import pytest
from app.services.transaction_opportunity import (
    OpportunitySignal, OpportunityEvidenceState, assess_transaction_opportunity,
)

def test_transaction_opportunity_scores_only_fresh_verified_factors():
    now = datetime(2026, 12, 22, 12, tzinfo=UTC)
    signals = [
        OpportunitySignal("team_urgency", .9, "league-context", now, OpportunityEvidenceState.VERIFIED),
        OpportunitySignal("role_change", .8, "depth-chart", now, OpportunityEvidenceState.VERIFIED),
        OpportunitySignal("usage_trend", .7, "usage-feed", now, OpportunityEvidenceState.VERIFIED),
    ]
    result = assess_transaction_opportunity(signals, as_of=now)
    assert result.score > .7
    assert result.coverage == .7
    assert result.decision_eligible is False
    assert "playoff_leverage" in result.excluded_factors

def test_unverified_or_stale_signals_are_excluded():
    now = datetime(2026, 12, 22, 12, tzinfo=UTC)
    signals = [
        OpportunitySignal("team_urgency", .9, "source", now, OpportunityEvidenceState.INFERRED),
        OpportunitySignal("role_change", .8, "source", now-timedelta(hours=30), OpportunityEvidenceState.VERIFIED),
    ]
    result = assess_transaction_opportunity(signals, as_of=now)
    assert result.score == 0
    assert result.coverage == 0
    assert set(result.excluded_factors) == {"team_urgency", "role_change", "usage_trend", "playoff_leverage", "opponent_need"}

def test_duplicate_and_invalid_values_fail_closed():
    now = datetime(2026, 12, 22, 12, tzinfo=UTC)
    signal = OpportunitySignal("team_urgency", .5, "source", now, OpportunityEvidenceState.VERIFIED)
    with pytest.raises(ValueError, match="duplicate"):
        assess_transaction_opportunity([signal, signal], as_of=now)
    bad = OpportunitySignal("team_urgency", 1.1, "source", now, OpportunityEvidenceState.VERIFIED)
    with pytest.raises(ValueError, match="between zero and one"):
        assess_transaction_opportunity([bad], as_of=now)
