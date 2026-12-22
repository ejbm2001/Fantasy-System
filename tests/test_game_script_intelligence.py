from datetime import UTC, datetime, timedelta
import pytest
from app.services.game_script_intelligence import (
    ScriptEvidence, ScriptState, forecast_game_scripts, evaluate_script_breaker,
)

def test_script_forecast_weights_sum_to_one_and_are_not_decision_eligible():
    now = datetime(2026, 12, 22, 12, tzinfo=UTC)
    evidence = ScriptEvidence("game-1", "HOME", "AWAY", 49.5, -4.5,
                              "market-feed", now, ScriptState.VERIFIED)
    result = forecast_game_scripts(evidence, as_of=now)
    assert round(sum(x.probability for x in result.hypotheses), 4) == 1.0
    assert result.decision_eligible is False
    assert result.confidence_label == "uncalibrated_heuristic"

def test_script_forecast_rejects_stale_and_unverified_evidence():
    now = datetime(2026, 12, 22, 12, tzinfo=UTC)
    stale = ScriptEvidence("g", "H", "A", 45, -3, "feed",
                           now-timedelta(hours=8), ScriptState.VERIFIED)
    with pytest.raises(ValueError, match="stale"):
        forecast_game_scripts(stale, as_of=now)
    unknown = ScriptEvidence("g", "H", "A", 45, -3, "feed", now, ScriptState.INFERRED)
    with pytest.raises(ValueError, match="verified"):
        forecast_game_scripts(unknown, as_of=now)

def test_script_breaker_compares_forecast_with_observed_game():
    now = datetime(2026, 12, 22, 12, tzinfo=UTC)
    evidence = ScriptEvidence("game-2", "H", "A", 46, -10,
                              "market-feed", now, ScriptState.VERIFIED)
    forecast = forecast_game_scripts(evidence, as_of=now)
    result = evaluate_script_breaker(forecast, home_points=10, away_points=13)
    assert result.observed_script == "low_scoring"
    assert result.was_broken == (result.predicted_script != "low_scoring")

def test_market_bounds_and_negative_scores_are_rejected():
    now = datetime(2026, 12, 22, 12, tzinfo=UTC)
    evidence = ScriptEvidence("g", "H", "A", 100, 0, "feed", now, ScriptState.VERIFIED)
    with pytest.raises(ValueError, match="bounds"):
        forecast_game_scripts(evidence, as_of=now)
