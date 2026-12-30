from datetime import UTC, datetime, timedelta

import pytest

from app.services.counterfactual_regret import (
    CounterfactualDecision,
    evaluate_counterfactual_regret,
)

NOW = datetime(2026, 12, 29, 20, tzinfo=UTC)
ISSUED = NOW - timedelta(days=2)
LOCK = NOW - timedelta(days=1)
CUTOFF = NOW - timedelta(hours=1)


def decision(**overrides):
    values = {
        "decision_key": "league-1-week-16-flex",
        "owner_id": "owner-1",
        "league_id": "league-1",
        "season": 2026,
        "week": 16,
        "scoring_configuration_hash": "a" * 64,
        "lineup_slot": "W/R/T",
        "issued_at": ISSUED,
        "lock_at": LOCK,
        "event_cutoff_at": CUTOFF,
        "alternatives": [
            {
                "player_id": "player-a",
                "projected_points": 20,
                "actual_points": 12,
                "projection_source_record_id": "projection-a",
                "projection_retrieved_at": ISSUED - timedelta(minutes=30),
                "actual_source_record_id": "result-a",
                "actual_source": "official-box-score",
                "actual_retrieved_at": NOW - timedelta(minutes=30),
                "selected": True,
            },
            {
                "player_id": "player-b",
                "projected_points": 15,
                "actual_points": 18,
                "projection_source_record_id": "projection-b",
                "projection_retrieved_at": ISSUED - timedelta(minutes=20),
                "actual_source_record_id": "result-b",
                "actual_source": "official-box-score",
                "actual_retrieved_at": NOW - timedelta(minutes=25),
                "selected": False,
            },
        ],
    }
    values.update(overrides)
    return CounterfactualDecision(**values)


def evaluate(payload=None, **kwargs):
    return evaluate_counterfactual_regret(
        payload or decision(),
        verified_feasible_player_ids=frozenset({"player-a", "player-b"}),
        verified_actual_record_ids=frozenset({"result-a", "result-b"}),
        now=NOW,
        **kwargs,
    )


def test_regret_compares_selected_player_with_verified_feasible_alternatives():
    report = evaluate()
    assert report["actual_regret_points"] == 6
    assert report["projected_regret_points"] == 5
    assert report["selected_actual_rank"] == 2
    assert report["best_actual_player_id"] == "player-b"
    assert report["best_projected_player_id"] == "player-a"
    assert report["decision_was_optimal_in_hindsight"] is False
    assert report["evaluation_type"] == "feasible_alternatives_only_hindsight_audit"


def test_regret_is_zero_when_selected_player_was_best_actual():
    payload = decision(alternatives=[
        decision().alternatives[0].model_copy(update={"actual_points": 22}),
        decision().alternatives[1],
    ])
    report = evaluate(payload)
    assert report["actual_regret_points"] == 0
    assert report["decision_was_optimal_in_hindsight"] is True


def test_unverified_feasibility_is_rejected():
    with pytest.raises(PermissionError, match="not verified feasible"):
        evaluate_counterfactual_regret(
            decision(),
            verified_feasible_player_ids=frozenset({"player-a"}),
            verified_actual_record_ids=frozenset({"result-a", "result-b"}),
            now=NOW,
        )


def test_unverified_actual_result_is_rejected():
    with pytest.raises(PermissionError, match="verified result claims"):
        evaluate_counterfactual_regret(
            decision(),
            verified_feasible_player_ids=frozenset({"player-a", "player-b"}),
            verified_actual_record_ids=frozenset({"result-a"}),
            now=NOW,
        )


def test_stale_projection_is_rejected():
    payload = decision(alternatives=[
        decision().alternatives[0].model_copy(
            update={"projection_retrieved_at": ISSUED - timedelta(days=1)}
        ),
        decision().alternatives[1],
    ])
    with pytest.raises(ValueError, match="stale at the original decision"):
        evaluate(payload)


def test_regret_cannot_be_scored_before_event_cutoff():
    with pytest.raises(ValueError, match="before the event cutoff"):
        evaluate_counterfactual_regret(
            decision(),
            verified_feasible_player_ids=frozenset({"player-a", "player-b"}),
            verified_actual_record_ids=frozenset({"result-a", "result-b"}),
            now=CUTOFF - timedelta(minutes=1),
        )


def test_counterfactual_requires_one_recorded_selection():
    with pytest.raises(ValueError, match="exactly one alternative"):
        decision(alternatives=[
            decision().alternatives[0].model_copy(update={"selected": False}),
            decision().alternatives[1].model_copy(update={"selected": False}),
        ])
