from datetime import UTC, datetime, timedelta

import pytest

from app.services.decision_engine import analyze_start_sit_scenarios
from app.services.scenario_engine import (
    MODEL_VERSION,
    AvailabilityEvidence,
    CandidateEvidence,
    OpponentWeaknessEvidence,
    PairOutcomeScenario,
    PlayerUsageEvidence,
    ScenarioDecisionInput,
    TeamOutcomeScenario,
    analyze_scenarios,
    build_projection_uncertainty_scenarios,
)

NOW = datetime(2026, 12, 7, 15, 0, tzinfo=UTC)


def candidate_evidence(player_id, opponent, *, confidence=0.9):
    return CandidateEvidence(
        player_id=player_id,
        opponent_team=opponent,
        usage=PlayerUsageEvidence(
            player_id=player_id,
            snap_share=0.82,
            route_participation=0.91,
            target_share=0.24,
            carries_per_game=3.5,
            red_zone_touches_per_game=1.2,
            role="starter",
            source="synthetic-usage-feed",
            source_record_id=f"usage-{player_id}",
            retrieved_at=NOW - timedelta(hours=1),
            confidence=confidence,
        ),
        opponent=OpponentWeaknessEvidence(
            team=opponent,
            pressure_rate=0.28,
            sack_rate=0.075,
            rush_yards_allowed_per_carry=4.5,
            te_yards_allowed_per_route=1.35,
            explosive_pass_rate_allowed=0.12,
            red_zone_td_rate_allowed=0.58,
            source="synthetic-opponent-feed",
            source_record_id=f"opponent-{opponent}",
            retrieved_at=NOW - timedelta(hours=2),
            confidence=confidence,
        ),
        availability=AvailabilityEvidence(
            player_id=player_id,
            player_status="active",
            quarterback_availability=0.95,
            offensive_line_availability=0.88,
            key_weapon_availability=0.9,
            opponent_front_seven_availability=0.86,
            opponent_secondary_availability=0.92,
            source="synthetic-availability-feed",
            source_record_id=f"availability-{player_id}",
            retrieved_at=NOW - timedelta(minutes=20),
            confidence=confidence,
        ),
    )


def decision(**overrides):
    values = {
        "league_id": "synthetic-return-league",
        "league_configuration_hash": "a" * 64,
        "league_truth_verified": True,
        "league_truth_retrieved_at": NOW - timedelta(hours=1),
        "scoring_format": "ppr",
        "lineup_slot": "FLEX",
        "recommended_player_id": "player-a",
        "alternative_player_id": "player-b",
        "recommended_eligibility_verified": True,
        "alternative_eligibility_verified": True,
        "evidence_gate_passed": True,
        "candidate_evidence": [
            candidate_evidence("player-a", "BUF"),
            candidate_evidence("player-b", "KC"),
        ],
        "pair_scenarios": [
            PairOutcomeScenario(
                label="starter-active",
                probability=0.85,
                recommended_points=18.0,
                alternative_points=10.0,
            ),
            PairOutcomeScenario(
                label="starter-inactive-backup-workload",
                probability=0.15,
                recommended_points=8.0,
                alternative_points=16.0,
            ),
        ],
        "team_scenarios": [
            TeamOutcomeScenario(
                label="favorable-game-script",
                probability=0.65,
                team_points=110.0,
                opponent_points=102.0,
            ),
            TeamOutcomeScenario(
                label="unfavorable-game-script",
                probability=0.35,
                team_points=95.0,
                opponent_points=105.0,
            ),
        ],
        "lock_at": NOW + timedelta(hours=1),
        "recommended_kickoff_at": NOW + timedelta(hours=2),
        "alternative_kickoff_at": NOW + timedelta(hours=3),
    }
    values.update(overrides)
    return ScenarioDecisionInput.model_validate(values)


def test_scenario_engine_weights_low_probability_backup_branch_and_team_win_chance():
    result = analyze_scenarios(decision(), now=NOW)

    assert result["model_version"] == MODEL_VERSION
    assert result["preferred_player_id"] == "player-a"
    assert result["expected_recommended_points"] == 16.5
    assert result["expected_alternative_points"] == 10.9
    assert result["expected_point_differential"] == 5.6
    assert result["probability_recommended_outscores_alternative"] == 0.85
    assert result["probability_alternative_outscores_recommended"] == 0.15
    assert result["team_win_probability"] == 0.65
    assert result["expected_team_point_differential"] == 1.7
    assert result["probability_basis"] == "scenario_weighted_uncalibrated"


def test_low_probability_scenario_is_visible_with_evidence_provenance():
    result = analyze_scenarios(decision(), now=NOW)

    assert result["low_probability_scenarios"] == [
        {
            "label": "starter-inactive-backup-workload",
            "probability": 0.15,
            "recommended_points": 8.0,
            "alternative_points": 16.0,
            "point_differential": -8.0,
        }
    ]
    assert result["overall_evidence_confidence"] == 0.9
    assert result["evidence_provenance"][0]["usage_source"] == "synthetic-usage-feed"
    assert result["evidence_provenance"][0]["opponent_source"] == "synthetic-opponent-feed"


@pytest.mark.parametrize(
    ("evidence_key", "timestamp", "message"),
    [
        ("usage", NOW - timedelta(hours=25), "usage for player-a evidence is stale"),
        ("opponent", NOW - timedelta(hours=25), "opponent defense for player-a evidence is stale"),
        ("availability", NOW - timedelta(hours=5), "availability for player-a evidence is stale"),
    ],
)
def test_stale_critical_evidence_blocks_scenario_analysis(evidence_key, timestamp, message):
    original = candidate_evidence("player-a", "BUF")
    changed_component = getattr(original, evidence_key).model_copy(
        update={"retrieved_at": timestamp}
    )
    changed = original.model_copy(update={evidence_key: changed_component})
    current = decision()
    candidate_rows = list(current.candidate_evidence)
    candidate_rows[0] = changed
    current = current.model_copy(update={"candidate_evidence": candidate_rows})

    with pytest.raises(ValueError, match=message):
        analyze_scenarios(current, now=NOW)


def test_scenario_analysis_fails_closed_for_unverified_inputs():
    with pytest.raises(ValueError, match="verified league truth"):
        decision(league_truth_verified=False)
    with pytest.raises(ValueError, match="both candidates"):
        decision(alternative_eligibility_verified=False)
    with pytest.raises(ValueError, match="safety gate"):
        decision(evidence_gate_passed=False)


def test_pair_and_team_scenario_probabilities_must_sum_to_one():
    with pytest.raises(ValueError, match="pair scenario probabilities"):
        decision(
            pair_scenarios=[
                PairOutcomeScenario(
                    label="a",
                    probability=0.7,
                    recommended_points=10,
                    alternative_points=8,
                ),
                PairOutcomeScenario(
                    label="b",
                    probability=0.2,
                    recommended_points=8,
                    alternative_points=10,
                ),
            ]
        )
    with pytest.raises(ValueError, match="team scenario probabilities"):
        decision(
            team_scenarios=[
                TeamOutcomeScenario(
                    label="a", probability=0.7, team_points=110, opponent_points=100
                ),
                TeamOutcomeScenario(
                    label="b", probability=0.2, team_points=90, opponent_points=100
                ),
            ]
        )


def test_low_confidence_evidence_is_flagged_instead_of_hidden():
    current = decision(
        candidate_evidence=[
            candidate_evidence("player-a", "BUF", confidence=0.45),
            candidate_evidence("player-b", "KC"),
        ]
    )

    result = analyze_scenarios(current, now=NOW)

    assert result["overall_evidence_confidence"] == 0.45
    assert "one or more critical evidence inputs have low confidence" in result["warnings"]


def test_out_player_cannot_be_used_as_a_start_sit_candidate():
    evidence = candidate_evidence("player-a", "BUF")
    changed_availability = evidence.availability.model_copy(update={"player_status": "out"})
    with pytest.raises(ValueError, match="out candidate"):
        decision(
            candidate_evidence=[
                evidence.model_copy(update={"availability": changed_availability}),
                candidate_evidence("player-b", "KC"),
            ]
        )


def test_primary_decision_engine_exposes_scenario_weighted_analysis():
    result = analyze_start_sit_scenarios(decision().model_dump(mode="python"), now=NOW)

    assert result["decision_type"] == "scenario_weighted_start_sit"
    assert result["preferred_player_id"] == "player-a"
    assert result["team_win_probability"] == 0.65



def test_projection_uncertainty_builder_preserves_means_and_probability_mass():
    scenarios = build_projection_uncertainty_scenarios(
        recommended_player_id="player-a",
        recommended_points=18.0,
        recommended_standard_deviation=4.0,
        alternative_player_id="player-b",
        alternative_points=15.0,
        alternative_standard_deviation=5.0,
    )

    assert len(scenarios) == 4
    assert sum(item.probability for item in scenarios) == pytest.approx(1.0)
    assert sum(item.probability * item.recommended_points for item in scenarios) == pytest.approx(
        18.0
    )
    assert sum(item.probability * item.alternative_points for item in scenarios) == pytest.approx(
        15.0
    )


def test_projection_uncertainty_builder_floors_points_at_zero_and_preserves_mean():
    scenarios = build_projection_uncertainty_scenarios(
        recommended_player_id="low-floor-player",
        recommended_points=2.0,
        recommended_standard_deviation=5.0,
        alternative_player_id="other-player",
        alternative_points=10.0,
        alternative_standard_deviation=2.0,
    )
    assert min(item.recommended_points for item in scenarios) == 0.0
    assert sum(item.probability for item in scenarios) == pytest.approx(1.0)
    assert sum(item.probability * item.recommended_points for item in scenarios) == pytest.approx(
        2.0
    )


@pytest.mark.parametrize(
    "overrides",
    [
        {"recommended_points": -1.0},
        {"alternative_standard_deviation": 0.0},
        {"recommended_standard_deviation": float("nan")},
    ],
)
def test_projection_uncertainty_builder_rejects_invalid_projection_inputs(overrides):
    values = {
        "recommended_player_id": "player-a",
        "recommended_points": 18.0,
        "recommended_standard_deviation": 4.0,
        "alternative_player_id": "player-b",
        "alternative_points": 15.0,
        "alternative_standard_deviation": 5.0,
    }
    values.update(overrides)
    with pytest.raises(ValueError):
        build_projection_uncertainty_scenarios(**values)
