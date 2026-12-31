from datetime import UTC, datetime, timedelta

import pytest
from pydantic import ValidationError

from app.services.joint_scenario_generator import (
    JointScenarioGenerationRequest,
    generate_joint_matchup_scenarios,
)

NOW = datetime(2026, 12, 29, 18, tzinfo=UTC)


def request(**overrides):
    values = {
        "league_id": "league-1",
        "league_configuration_hash": "a" * 64,
        "scoring_format": "standard",
        "slot_counts": {"QB": 1, "WR": 1},
        "user_lineup": {
            "QB": [{"player_id": "qb-a", "eligible_slots": ["QB"], "eligibility_verified": True}],
            "WR": [{"player_id": "wr-a", "eligible_slots": ["WR"], "eligibility_verified": True}],
        },
        "opponent_lineup": {
            "QB": [{"player_id": "qb-b", "eligible_slots": ["QB"], "eligibility_verified": True}],
            "WR": [{"player_id": "wr-b", "eligible_slots": ["WR"], "eligibility_verified": True}],
        },
        "issued_at": NOW - timedelta(minutes=10),
        "lock_at": NOW + timedelta(hours=1),
        "event_cutoff_at": NOW + timedelta(hours=3),
        "environments": [
            {
                "label": "neutral",
                "probability": 0.7,
                "player_outcomes": {
                    "qb-a": [15, 20], "wr-a": [8, 12],
                    "qb-b": [14, 19], "wr-b": [9, 13],
                },
                "source": "verified-model",
                "source_record_id": "env-neutral-1",
                "model_version": "distribution-v1",
                "retrieved_at": NOW - timedelta(minutes=5),
                "confidence": 0.8,
            },
            {
                "label": "high-scoring",
                "probability": 0.3,
                "player_outcomes": {
                    "qb-a": [22, 28], "wr-a": [14, 20],
                    "qb-b": [20, 26], "wr-b": [13, 19],
                },
                "source": "verified-model",
                "source_record_id": "env-high-1",
                "model_version": "distribution-v1",
                "retrieved_at": NOW - timedelta(minutes=5),
                "confidence": 0.8,
            },
        ],
        "samples_per_environment": 20,
        "random_seed": 42,
    }
    values.update(overrides)
    return JointScenarioGenerationRequest(**values)


def test_generator_builds_complete_weighted_joint_scenarios():
    result = generate_joint_matchup_scenarios(request(), now=NOW)
    matchup = result["matchup"]
    assert len(matchup.scenarios) == 40
    assert abs(sum(item.probability for item in matchup.scenarios) - 1.0) < 1e-9
    expected_players = {"qb-a", "wr-a", "qb-b", "wr-b"}
    assert all(set(item.player_points) == expected_players for item in matchup.scenarios)
    assert len(result["scenario_provenance"]) == 40
    assert result["generation"]["calibrated"] is False


def test_generator_is_deterministic_for_a_fixed_seed():
    first = generate_joint_matchup_scenarios(request(), now=NOW)
    second = generate_joint_matchup_scenarios(request(), now=NOW)
    assert [item.model_dump() for item in first["matchup"].scenarios] == [
        item.model_dump() for item in second["matchup"].scenarios
    ]


def test_generator_rejects_missing_player_distribution():
    payload = request()
    environments = payload.environments.copy()
    broken = environments[0].model_copy(
        update={"player_outcomes": {"qb-a": [10, 11]}}
    )
    environments[0] = broken
    invalid = payload.model_copy(update={"environments": environments})
    with pytest.raises(ValueError, match="exactly every player"):
        generate_joint_matchup_scenarios(invalid, now=NOW)


def test_generator_rejects_environment_probabilities_not_summing_to_one():
    with pytest.raises(ValidationError, match="probabilities must sum to 1"):
        request(environments=[
            request().environments[0].model_copy(update={"probability": 0.6}),
            request().environments[1].model_copy(update={"probability": 0.3}),
        ])


def test_generator_rejects_stale_environment_data():
    payload = request()
    old_environment = payload.environments[0].model_copy(
        update={"retrieved_at": NOW - timedelta(hours=7)}
    )
    invalid = payload.model_copy(
        update={"environments": [old_environment, payload.environments[1]]}
    )
    with pytest.raises(ValueError, match="stale or future-dated"):
        generate_joint_matchup_scenarios(invalid, now=NOW)



def test_joint_outcome_samples_preserve_player_dependence():
    base = request().environments[0].model_dump()
    base["probability"] = 1.0
    base["player_outcomes"] = {}
    base["joint_outcome_samples"] = [
        {"qb-a": 30, "wr-a": 20, "qb-b": 10, "wr-b": 5},
        {"qb-a": 10, "wr-a": 5, "qb-b": 30, "wr-b": 20},
    ]
    result = generate_joint_matchup_scenarios(
        request(environments=[base], samples_per_environment=20), now=NOW
    )
    rows = [scenario.player_points for scenario in result["matchup"].scenarios]
    assert all(
        (row["qb-a"], row["wr-a"], row["qb-b"], row["wr-b"])
        in {(30.0, 20.0, 10.0, 5.0), (10.0, 5.0, 30.0, 20.0)}
        for row in rows
    )
    assert result["generation"]["dependence_assumption"] == "empirical_joint_player_outcomes"
    assert result["generation"]["joint_environment_count"] == 1
    assert result["generation"]["independent_environment_count"] == 0
    assert result["generation"]["calibrated"] is False


def test_joint_outcome_samples_reject_incomplete_or_inconsistent_player_rows():
    base = request().environments[0].model_dump()
    base["probability"] = 1.0
    base["player_outcomes"] = {}
    base["joint_outcome_samples"] = [
        {"qb-a": 20, "wr-a": 10, "qb-b": 15, "wr-b": 8},
        {"qb-a": 18, "wr-a": 9, "qb-b": 16},
    ]
    with pytest.raises(ValidationError, match="same player identities"):
        request(environments=[base])



def test_joint_generator_accepts_negative_fantasy_outcomes():
    base = request().environments[0].model_dump()
    base["probability"] = 1.0
    base["player_outcomes"] = {
        "qb-a": [-2.0, 18.0], "wr-a": [-1.5, 12.0],
        "qb-b": [-3.0, 16.0], "wr-b": [-2.0, 11.0],
    }
    result = generate_joint_matchup_scenarios(
        request(environments=[base], samples_per_environment=20), now=NOW
    )
    assert any(
        points < 0
        for scenario in result["matchup"].scenarios
        for points in scenario.player_points.values()
    )


def test_joint_sample_rows_accept_negative_fantasy_outcomes():
    base = request().environments[0].model_dump()
    base["probability"] = 1.0
    base["player_outcomes"] = {}
    base["joint_outcome_samples"] = [
        {"qb-a": -2.0, "wr-a": 10.0, "qb-b": 12.0, "wr-b": -1.0},
        {"qb-a": 20.0, "wr-a": -3.0, "qb-b": -2.0, "wr-b": 15.0},
    ]
    result = generate_joint_matchup_scenarios(
        request(environments=[base], samples_per_environment=20), now=NOW
    )
    assert any(
        points < 0
        for scenario in result["matchup"].scenarios
        for points in scenario.player_points.values()
    )
