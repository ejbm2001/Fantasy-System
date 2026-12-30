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
        "model_version": "dna-v1",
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


def verified_claims(payload):
    scope = {
        "owner_id": payload.owner_id,
        "league_id": payload.league_id,
        "season": payload.season,
        "week": payload.week,
        "scoring_configuration_hash": payload.scoring_configuration_hash.lower(),
        "lineup_slot": payload.lineup_slot.upper(),
    }
    projection_claims = {}
    actual_claims = {}
    for item in payload.alternatives:
        projection_claims[item.projection_source_record_id] = {
            **scope,
            "player_id": item.player_id,
            "model_version": payload.model_version,
            "projected_points": item.projected_points,
            "retrieved_at": item.projection_retrieved_at,
        }
        actual_claims[item.actual_source_record_id] = {
            "league_id": payload.league_id,
            "season": payload.season,
            "week": payload.week,
            "scoring_configuration_hash": payload.scoring_configuration_hash.lower(),
            "player_id": item.player_id,
            "actual_points": item.actual_points,
            "actual_source": item.actual_source,
            "retrieved_at": item.actual_retrieved_at,
        }
    return scope, projection_claims, actual_claims


def evaluate(payload=None, **kwargs):
    payload = payload or decision()
    scope, projections, actuals = verified_claims(payload)
    return evaluate_counterfactual_regret(
        payload,
        verified_feasible_player_ids=frozenset({"player-a", "player-b"}),
        verified_feasibility_scope=scope,
        verified_projection_claims=projections,
        verified_actual_claims=actuals,
        now=NOW,
        **kwargs,
    )

def test_regret_compares_selected_player_with_verified_feasible_alternatives():
    report = evaluate()
    assert report["actual_regret_points"] == 6
    assert report["projected_regret_points"] == 0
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
    payload = decision()
    scope, projections, actuals = verified_claims(payload)
    with pytest.raises(PermissionError, match="not verified feasible"):
        evaluate_counterfactual_regret(
            payload,
            verified_feasible_player_ids=frozenset({"player-a"}),
            verified_feasibility_scope=scope,
            verified_projection_claims=projections,
            verified_actual_claims=actuals,
            now=NOW,
        )


def test_unverified_actual_result_is_rejected():
    with pytest.raises(PermissionError, match="verified result claims"):
        payload = decision()
        scope, projections, actuals = verified_claims(payload)
        actuals.pop("result-b")
        evaluate_counterfactual_regret(
            payload,
            verified_feasible_player_ids=frozenset({"player-a", "player-b"}),
            verified_feasibility_scope=scope,
            verified_projection_claims=projections,
            verified_actual_claims=actuals,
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
        payload = decision()
        scope, projections, actuals = verified_claims(payload)
        evaluate_counterfactual_regret(
            payload,
            verified_feasible_player_ids=frozenset({"player-a", "player-b"}),
            verified_feasibility_scope=scope,
            verified_projection_claims=projections,
            verified_actual_claims=actuals,
            now=CUTOFF - timedelta(minutes=1),
        )


def test_counterfactual_requires_one_recorded_selection():
    with pytest.raises(ValueError, match="exactly one alternative"):
        decision(alternatives=[
            decision().alternatives[0].model_copy(update={"selected": False}),
            decision().alternatives[1].model_copy(update={"selected": False}),
        ])



def test_projection_claim_must_match_original_decision_scope_and_value():
    payload = decision()
    scope, projections, actuals = verified_claims(payload)
    projections["projection-a"]["projected_points"] = 99
    with pytest.raises(PermissionError, match="projection source claim"):
        evaluate_counterfactual_regret(
            payload,
            verified_feasible_player_ids=frozenset({"player-a", "player-b"}),
            verified_feasibility_scope=scope,
            verified_projection_claims=projections,
            verified_actual_claims=actuals,
            now=NOW,
        )


def test_feasibility_scope_must_match_exact_league_and_scoring():
    payload = decision()
    scope, projections, actuals = verified_claims(payload)
    scope["league_id"] = "other-league"
    with pytest.raises(PermissionError, match="feasible-player scope"):
        evaluate_counterfactual_regret(
            payload,
            verified_feasible_player_ids=frozenset({"player-a", "player-b"}),
            verified_feasibility_scope=scope,
            verified_projection_claims=projections,
            verified_actual_claims=actuals,
            now=NOW,
        )
