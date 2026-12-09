from datetime import UTC, datetime, timedelta

import pytest

from app.services.decision_engine import evaluate_waiver_candidate
from app.services.waiver_optimizer import (
    WaiverEvidence,
    WaiverOptimizationInput,
    WaiverPlayerContext,
    WaiverScenario,
    optimize_waiver_move,
)

NOW = datetime(2026, 12, 9, 12, tzinfo=UTC)


def player(player_id, position, **overrides):
    evidence = [
        WaiverEvidence(
            category=category,
            source=f"synthetic-{category}",
            source_record_id=f"{player_id}-{category}-1",
            retrieved_at=NOW - timedelta(minutes=30),
            state="verified",
            confidence=0.9,
        )
        for category in (
            "team_assignment",
            "transaction",
            "injury",
            "depth_chart",
            "player_usage",
            "opponent_defense",
            "schedule",
        )
    ]
    values = {
        "player_id": player_id,
        "position": position,
        "nfl_team": "BUF",
        "snap_share": 0.75,
        "route_participation": 0.80 if position in {"WR", "TE"} else None,
        "target_share": 0.18 if position in {"WR", "TE"} else None,
        "carry_share": 0.65 if position == "RB" else None,
        "red_zone_opportunities_per_game": 1.5,
        "role_summary": "Synthetic test role with verified opportunity evidence",
        "schedule_opponents": ["KC", "NYJ", "MIA"],
        "bye_weeks": [],
        "evidence": evidence,
    }
    values.update(overrides)
    return WaiverPlayerContext.model_validate(values)


def decision(**overrides):
    values = {
        "owner_id": "tenant-a",
        "provider": "yahoo",
        "league_id": "league-a",
        "season": 2026,
        "week": 14,
        "league_configuration_hash": "a" * 64,
        "league_truth_verified": True,
        "waiver_pool_eligibility_status": "allow",
        "roster_snapshot_verified": True,
        "move_intent": "temporary",
        "short_term_weeks": 2,
        "positional_need": "critical",
        "waiver_priority": 1,
        "add_player": player("player-add", "RB"),
        "drop_player": player("player-drop", "RB"),
        "scenarios": [
            WaiverScenario(
                name="base",
                probability=0.6,
                add_weekly_points=[12, 13, 11],
                drop_weekly_points=[8, 8, 8],
            ),
            WaiverScenario(
                name="downside",
                probability=0.4,
                add_weekly_points=[7, 8, 8],
                drop_weekly_points=[10, 9, 9],
            ),
        ],
        "checked_at": NOW,
    }
    values.update(overrides)
    return WaiverOptimizationInput.model_validate(values)


def test_temporary_waiver_move_uses_explicit_short_term_scenarios():
    result = optimize_waiver_move(decision(), now=NOW)

    assert result["status"] == "EVALUATED"
    assert result["recommendation"] == "add"
    assert result["expected_short_term_delta"] == 3.8
    assert result["expected_full_horizon_delta"] == 5.2
    assert result["probability_add_outscores_drop_short_term"] == 0.6
    assert result["probability_add_outscores_drop_over_horizon"] == 0.6
    assert result["uncertainty"]["probability_is_calibrated"] is False
    assert result["evidence_provenance"]["player-add"]


def test_permanent_move_uses_full_horizon_not_temporary_window():
    item = decision(
        move_intent="permanent",
        short_term_weeks=1,
        scenarios=[
            WaiverScenario(
                name="early_pop_late_fade",
                probability=0.7,
                add_weekly_points=[14, 6, 5],
                drop_weekly_points=[8, 10, 10],
            ),
            WaiverScenario(
                name="steady_drop",
                probability=0.3,
                add_weekly_points=[8, 6, 5],
                drop_weekly_points=[10, 10, 10],
            ),
        ],
    )
    result = optimize_waiver_move(item, now=NOW)

    assert result["expected_short_term_delta"] > 0
    assert result["expected_full_horizon_delta"] < 0
    assert result["recommendation"] == "hold"


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("league_truth_verified", False, "verified league truth"),
        ("waiver_pool_eligibility_status", "block", "eligibility must be allowed"),
        ("roster_snapshot_verified", False, "verified roster snapshot"),
    ],
)
def test_waiver_optimizer_fails_closed_without_verified_scope(field, value, message):
    with pytest.raises(ValueError, match=message):
        optimize_waiver_move(decision(**{field: value}), now=NOW)


def test_waiver_optimizer_rejects_unknown_stale_or_low_confidence_evidence():
    add = decision().add_player
    evidence = list(add.evidence)
    evidence[2] = evidence[2].model_copy(update={"state": "unknown"})
    with pytest.raises(ValueError, match="injury evidence is unknown"):
        optimize_waiver_move(decision(add_player=add.model_copy(update={"evidence": evidence})), now=NOW)

    evidence[2] = evidence[2].model_copy(
        update={"state": "verified", "retrieved_at": NOW - timedelta(hours=5)}
    )
    with pytest.raises(ValueError, match="injury evidence is stale"):
        optimize_waiver_move(decision(add_player=add.model_copy(update={"evidence": evidence})), now=NOW)

    evidence[2] = evidence[2].model_copy(
        update={"retrieved_at": NOW - timedelta(minutes=30), "confidence": 0.4}
    )
    result = optimize_waiver_move(
        decision(add_player=add.model_copy(update={"evidence": evidence})), now=NOW
    )
    assert result["status"] == "BLOCK"
    assert result["recommendation"] == "blocked"


def test_scenario_probabilities_must_be_explicit_and_sum_to_one():
    with pytest.raises(ValueError, match="sum to 1"):
        decision(
            scenarios=[
                WaiverScenario(
                    name="base",
                    probability=0.8,
                    add_weekly_points=[12, 13, 11],
                    drop_weekly_points=[8, 8, 8],
                ),
                WaiverScenario(
                    name="downside",
                    probability=0.4,
                    add_weekly_points=[7, 8, 8],
                    drop_weekly_points=[10, 9, 9],
                ),
            ]
        )


def test_player_context_requires_usage_metric_and_distinct_players():
    with pytest.raises(ValueError, match="usage metric"):
        player(
            "player-empty",
            "RB",
            snap_share=None,
            route_participation=None,
            target_share=None,
            carry_share=None,
            red_zone_opportunities_per_game=None,
        )
    with pytest.raises(ValueError, match="different"):
        decision(drop_player=player("player-add", "RB"))


def test_waiver_optimizer_rejects_future_dated_evidence_and_clock():
    add = decision().add_player
    evidence = list(add.evidence)
    evidence[0] = evidence[0].model_copy(update={"retrieved_at": NOW + timedelta(minutes=1)})
    with pytest.raises(ValueError, match="future-dated"):
        optimize_waiver_move(decision(add_player=add.model_copy(update={"evidence": evidence})), now=NOW)
    with pytest.raises(ValueError, match="cannot precede"):
        optimize_waiver_move(decision(), now=NOW - timedelta(minutes=1))


def test_primary_decision_engine_routes_waiver_optimizer():
    result = evaluate_waiver_candidate(decision(), now=NOW)

    assert result["model_version"] == "dna-waiver-scenario-1"
    assert result["status"] == "EVALUATED"
