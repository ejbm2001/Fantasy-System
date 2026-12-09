from datetime import UTC, datetime, timedelta

import pytest

from app.services.market_environment import (
    GameMarketEvidence,
    evaluate_game_market_context,
)

NOW = datetime(2026, 12, 8, 15, 0, tzinfo=UTC)
KICKOFF = NOW + timedelta(hours=3)


def market(**overrides):
    values = {
        "game_id": "synthetic-game-1",
        "home_team": "BUF",
        "away_team": "KC",
        "sportsbook": "Synthetic Sportsbook",
        "source_record_id": "synthetic-market-1",
        "retrieved_at": NOW - timedelta(minutes=30),
        "kickoff_at": KICKOFF,
        "game_total_points": 48.5,
        "home_spread": -3.5,
        "home_implied_team_total": 26.0,
        "away_implied_team_total": 22.5,
        "confidence": 0.9,
    }
    values.update(overrides)
    return GameMarketEvidence.model_validate(values)


def test_market_context_exposes_game_total_and_team_implied_totals_for_kicker():
    result = evaluate_game_market_context(
        market(), team="BUF", opponent_team="KC", position_group="K", now=NOW
    )

    assert result["game_total_points"] == 48.5
    assert result["team_implied_total_points"] == 26.0
    assert result["opponent_implied_total_points"] == 22.5
    assert result["sportsbook"] == "Synthetic Sportsbook"
    assert result["source_record_id"] == "synthetic-market-1"
    assert result["position_group"] == "K"
    assert "high_game_total" not in result["signals"]


def test_low_opponent_implied_total_is_positive_dst_context_not_a_projection():
    low_total = market(
        game_total_points=39.5,
        home_spread=-3.5,
        home_implied_team_total=21.5,
        away_implied_team_total=18.0,
    )
    result = evaluate_game_market_context(
        low_total, team="BUF", opponent_team="KC", position_group="DST", now=NOW
    )

    assert "low_game_total" in result["signals"]
    assert result["team_implied_total_points"] == 21.5
    assert result["opponent_implied_total_points"] == 18.0
    assert "low_opponent_implied_total" not in result["signals"]


def test_low_team_total_is_a_kicker_risk_signal():
    low_total = market(
        game_total_points=39.5,
        home_spread=7.5,
        home_implied_team_total=16.0,
        away_implied_team_total=23.5,
    )
    result = evaluate_game_market_context(
        low_total, team="BUF", opponent_team="KC", position_group="K", now=NOW
    )

    assert "low_own_team_implied_total" in result["unfavorable_context"]
    assert "low_game_total" in result["unfavorable_context"]


@pytest.mark.parametrize(
    "overrides",
    [
        {"home_implied_team_total": 30.0, "away_implied_team_total": 22.5},
        {"home_spread": -8.0},
        {"home_team": "BUF", "away_team": "BUF"},
    ],
)
def test_inconsistent_market_lines_are_rejected(overrides):
    with pytest.raises(ValueError):
        market(**overrides)


def test_market_context_rejects_wrong_game_and_stale_or_future_lines():
    with pytest.raises(ValueError, match="exact game"):
        evaluate_game_market_context(
            market(), team="BUF", opponent_team="NYJ", position_group="K", now=NOW
        )
    with pytest.raises(ValueError, match="stale or future-dated"):
        evaluate_game_market_context(
            market(retrieved_at=NOW - timedelta(hours=7)),
            team="BUF",
            opponent_team="KC",
            position_group="K",
            now=NOW,
        )
    with pytest.raises(ValueError, match="stale or future-dated"):
        evaluate_game_market_context(
            market(retrieved_at=NOW + timedelta(minutes=1)),
            team="BUF",
            opponent_team="KC",
            position_group="K",
            now=NOW,
        )


def test_market_context_rejects_evaluation_after_kickoff_and_unsupported_positions():
    with pytest.raises(ValueError, match="before kickoff"):
        evaluate_game_market_context(
            market(), team="BUF", opponent_team="KC", position_group="K", now=KICKOFF
        )
    with pytest.raises(ValueError, match="supports K and DST"):
        evaluate_game_market_context(
            market(), team="BUF", opponent_team="KC", position_group="QB", now=NOW
        )
