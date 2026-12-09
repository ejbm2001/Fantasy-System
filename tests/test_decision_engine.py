from datetime import UTC, datetime, timedelta

import pytest

from app.services.market_environment import GameMarketEvidence
from app.services.decision_engine import (
    MODEL_VERSION,
    PlayerProjection,
    StartSitComparisonInput,
    compare_start_sit,
    evaluate_dst_market_candidate,
)

NOW = datetime(2026, 12, 7, 15, 0, tzinfo=UTC)


def projection(player_id, points, sd=5.0):
    return PlayerProjection(
        player_id=player_id,
        projected_points=points,
        standard_deviation=sd,
        source="test-projection-feed",
        source_record_id=f"record-{player_id}",
        retrieved_at=NOW - timedelta(minutes=10),
    )


def comparison(**overrides):
    values = {
        "league_id": "131831",
        "league_configuration_hash": "a" * 64,
        "league_truth_verified": True,
        "league_truth_retrieved_at": NOW - timedelta(hours=1),
        "scoring_format": "ppr",
        "lineup_slot": "FLEX",
        "recommended_candidate": projection("player-a", 16.0),
        "alternative_candidate": projection("player-b", 12.0),
        "recommended_eligibility_verified": True,
        "alternative_eligibility_verified": True,
        "decision_gate_passed": True,
        "lock_at": NOW + timedelta(hours=1),
        "recommended_kickoff_at": NOW + timedelta(hours=2),
        "alternative_kickoff_at": NOW + timedelta(hours=3),
    }
    values.update(overrides)
    return StartSitComparisonInput.model_validate(values)


def test_comparison_returns_expected_edge_and_uncalibrated_probability():
    result = compare_start_sit(comparison(), now=NOW)
    assert result["model_version"] == MODEL_VERSION
    assert result["preferred_player_id"] == "player-a"
    assert result["expected_point_differential"] == 4.0
    assert result["probability_recommended_candidate_outscores_alternative"] > 0.5
    assert result["probability_basis"] == "normal_approximation_uncalibrated"
    assert result["is_team_win_probability"] is False
    assert result["differential_p10"] < 4.0 < result["differential_p90"]


def test_comparison_can_prefer_the_alternative_candidate():
    result = compare_start_sit(
        comparison(
            recommended_candidate=projection("player-a", 10.0),
            alternative_candidate=projection("player-b", 14.0),
        ),
        now=NOW,
    )
    assert result["preferred_player_id"] == "player-b"
    assert result["edge_direction"] == "alternative_candidate"
    assert result["probability_recommended_candidate_outscores_alternative"] < 0.5


def test_equal_projections_report_no_edge():
    result = compare_start_sit(
        comparison(
            recommended_candidate=projection("player-a", 12.0),
            alternative_candidate=projection("player-b", 12.0),
        ),
        now=NOW,
    )
    assert result["preferred_player_id"] is None
    assert result["edge_direction"] == "no_projected_edge"
    assert result["probability_recommended_candidate_outscores_alternative"] == 0.5


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("league_truth_verified", False, "verified league truth"),
        ("recommended_eligibility_verified", False, "both candidates"),
        ("alternative_eligibility_verified", False, "both candidates"),
        ("decision_gate_passed", False, "safety gate"),
    ],
)
def test_comparison_fails_closed_without_verified_prerequisites(field, value, message):
    with pytest.raises(ValueError, match=message):
        comparison(**{field: value})


def test_comparison_rejects_same_player_and_incompatible_timing():
    with pytest.raises(ValueError, match="different players"):
        comparison(alternative_candidate=projection("player-a", 12.0))
    with pytest.raises(ValueError, match="no later"):
        comparison(
            lock_at=NOW + timedelta(hours=4),
            alternative_kickoff_at=NOW + timedelta(hours=3),
        )


def test_comparison_rejects_stale_or_future_projections():
    stale = projection("player-a", 16.0)
    stale.retrieved_at = NOW - timedelta(hours=7)
    with pytest.raises(ValueError, match="stale or future-dated"):
        compare_start_sit(comparison(recommended_candidate=stale), now=NOW)

    future = projection("player-b", 12.0)
    future.retrieved_at = NOW + timedelta(minutes=1)
    with pytest.raises(ValueError, match="stale or future-dated"):
        compare_start_sit(comparison(alternative_candidate=future), now=NOW)


def test_comparison_rejects_stale_league_truth_and_naive_clock():
    with pytest.raises(ValueError, match="league truth is stale"):
        compare_start_sit(
            comparison(league_truth_retrieved_at=NOW - timedelta(days=8)),
            now=NOW,
        )
    with pytest.raises(ValueError, match="timezone"):
        compare_start_sit(comparison(), now=datetime(2026, 12, 7, 15, 0))


def test_comparison_rejects_after_lock():
    with pytest.raises(ValueError, match="before lineup lock"):
        compare_start_sit(comparison(), now=NOW + timedelta(hours=2))


def test_projection_requires_finite_values_and_source_provenance():
    with pytest.raises(ValueError, match="finite"):
        projection("player-a", float("nan"))
    with pytest.raises(ValueError, match="Field required"):
        PlayerProjection.model_validate(
            {
                "player_id": "player-a",
                "projected_points": 10,
                "standard_deviation": 4,
                "source_record_id": "record-a",
                "retrieved_at": NOW,
            }
        )


def test_comparison_withholds_probability_when_projection_uncertainty_is_missing():
    result = compare_start_sit(
        comparison(
            recommended_candidate=projection("player-a", 16.0, sd=None),
            alternative_candidate=projection("player-b", 12.0, sd=None),
        ),
        now=NOW,
    )
    assert result["preferred_player_id"] == "player-a"
    assert result["expected_point_differential"] == 4.0
    assert result["probability_recommended_candidate_outscores_alternative"] is None
    assert result["differential_p10"] is None
    assert result["differential_p90"] is None
    assert result["probability_basis"] == "unavailable_projection_uncertainty"



def test_primary_decision_engine_routes_dst_market_context():
    market = GameMarketEvidence(
        game_id="synthetic-dst-game",
        home_team="BUF",
        away_team="KC",
        sportsbook="Synthetic Sportsbook",
        source_record_id="dst-market-1",
        retrieved_at=NOW - timedelta(minutes=30),
        kickoff_at=NOW + timedelta(hours=3),
        game_total_points=39.5,
        home_spread=-3.5,
        home_implied_team_total=21.5,
        away_implied_team_total=18.0,
        confidence=0.9,
    )

    result = evaluate_dst_market_candidate(
        market, team="BUF", opponent_team="KC", now=NOW
    )

    assert result["position_group"] == "DST"
    assert result["opponent_implied_total_points"] == 18.0
    assert "low_opponent_implied_total" in result["favorable_context"]
    assert "low_game_total" in result["favorable_context"]
    assert "turnover" in " ".join(result["limitations"]).lower()
