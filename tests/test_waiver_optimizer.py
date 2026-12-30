from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.db.base import Base
from app.db.models import LeagueProfileRow, LeagueRosterPlayerRow
from app.services.decision_engine import (
    evaluate_and_record_waiver_candidate as route_and_capture_waiver,
)
from app.services.decision_engine import evaluate_waiver_candidate
from app.services.waiver_accuracy import record_waiver_outcome, waiver_accuracy_report
from app.services.waiver_availability import WaiverPoolSnapshot
from app.services.waiver_ranker import WaiverCandidateEligibility, rank_waiver_candidates
from app.services.waiver_optimizer import (
    WaiverEvidence,
    WaiverOptimizationInput,
    WaiverPlayerContext,
    WaiverScenario,
    evaluate_and_record_waiver_candidate,
    optimize_waiver_move,
)

NOW = datetime(2026, 12, 9, 12, tzinfo=UTC)


@pytest.fixture
def session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add(
            LeagueProfileRow(
                owner_id="tenant-a",
                provider="yahoo",
                provider_user_id="yahoo-user-1",
                provider_league_id="league-a",
                provider_team_id="team-1",
                season=2026,
                configuration={"roster": {"RB": 2}},
                configuration_hash="a" * 64,
                verification_state="verified",
                retrieved_at=NOW - timedelta(minutes=30),
            )
        )
        db.add(
            LeagueRosterPlayerRow(
                owner_id="tenant-a",
                provider="yahoo",
                provider_user_id="yahoo-user-1",
                provider_league_id="league-a",
                season=2026,
                canonical_player_id="player-drop",
                position="RB",
                eligible_positions=["RB"],
                verification_state="verified",
                source_provider="yahoo",
                source_record_id="yahoo-player-drop",
                retrieved_at=NOW - timedelta(minutes=30),
            )
        )
        db.flush()
        yield db
    engine.dispose()


def make_pool(**overrides):
    values = {
        "owner_id": "tenant-a",
        "provider": "yahoo",
        "provider_user_id": "yahoo-user-1",
        "provider_league_id": "league-a",
        "season": 2026,
        "source_provider": "yahoo",
        "source_record_id": "yahoo-league-available-players-1",
        "verification_state": "verified",
        "complete": True,
        "retrieved_at": NOW - timedelta(minutes=30),
        "available_player_ids": ("player-add", "player-other"),
    }
    values.update(overrides)
    return WaiverPoolSnapshot(**values)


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


def run(session, item=None, pool=None):
    return optimize_waiver_move(
        session,
        item or decision(),
        pool=make_pool() if pool is None else pool,
        now=NOW,
    )


def test_temporary_waiver_move_uses_explicit_short_term_scenarios(session):
    result = run(session)

    assert result["status"] == "EVALUATED"
    assert result["recommendation"] == "add"
    assert result["expected_short_term_delta"] == 3.8
    assert result["expected_full_horizon_delta"] == 5.2
    assert result["probability_add_outscores_drop_short_term"] == 0.6
    assert result["probability_add_outscores_drop_over_horizon"] == 0.6
    assert result["uncertainty"]["probability_is_calibrated"] is False
    assert result["evidence_provenance"]["player-add"]
    assert result["waiver_eligibility"]["status"] == "allow"


def test_permanent_move_uses_full_horizon_not_temporary_window(session):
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
    result = run(session, item)

    assert result["expected_short_term_delta"] > 0
    assert result["expected_full_horizon_delta"] < 0
    assert result["recommendation"] == "hold"


def test_waiver_optimizer_uses_persisted_league_roster_and_complete_pool(session):
    with pytest.raises(ValueError, match="verified league truth"):
        session.query(LeagueProfileRow).delete()
        session.flush()
        run(session)

    session.rollback()


def test_waiver_optimizer_blocks_unverified_or_incomplete_pool(session):
    with pytest.raises(ValueError, match="not verified"):
        run(session, pool=make_pool(verification_state="unknown"))
    with pytest.raises(ValueError, match="incomplete"):
        run(session, pool=make_pool(complete=False))
    with pytest.raises(ValueError, match="not listed"):
        run(session, pool=make_pool(available_player_ids=("player-other",)))


def test_waiver_optimizer_requires_drop_on_verified_fresh_roster(session):
    session.query(LeagueRosterPlayerRow).delete()
    session.flush()
    with pytest.raises(ValueError, match="not on this team's"):
        run(session)
    session.rollback()


def test_waiver_optimizer_rejects_unknown_stale_or_low_confidence_evidence(session):
    add = decision().add_player
    evidence = list(add.evidence)
    evidence[2] = evidence[2].model_copy(update={"state": "unknown"})
    with pytest.raises(ValueError, match="injury evidence is unknown"):
        run(session, decision(add_player=add.model_copy(update={"evidence": evidence})))

    evidence[2] = evidence[2].model_copy(
        update={"state": "verified", "retrieved_at": NOW - timedelta(hours=5)}
    )
    with pytest.raises(ValueError, match="injury evidence is stale"):
        run(session, decision(add_player=add.model_copy(update={"evidence": evidence})))

    evidence[2] = evidence[2].model_copy(
        update={"retrieved_at": NOW - timedelta(minutes=30), "confidence": 0.4}
    )
    result = run(session, decision(add_player=add.model_copy(update={"evidence": evidence})))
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


def test_waiver_optimizer_rejects_future_dated_evidence_and_clock(session):
    add = decision().add_player
    evidence = list(add.evidence)
    evidence[0] = evidence[0].model_copy(update={"retrieved_at": NOW + timedelta(minutes=1)})
    with pytest.raises(ValueError, match="future-dated"):
        run(session, decision(add_player=add.model_copy(update={"evidence": evidence})))
    with pytest.raises(ValueError, match="cannot precede"):
        optimize_waiver_move(
            session,
            decision(),
            pool=make_pool(),
            now=NOW - timedelta(minutes=1),
        )


def test_primary_decision_engine_routes_waiver_optimizer(session):
    result = evaluate_waiver_candidate(session, decision(), pool=make_pool(), now=NOW)

    assert result["model_version"] == "dna-waiver-scenario-1"
    assert result["status"] == "EVALUATED"


def test_evaluated_waiver_candidate_is_captured_in_immutable_prediction_ledger(session):
    result = evaluate_and_record_waiver_candidate(
        session,
        decision(),
        pool=make_pool(),
        decision_key="tenant-a-league-a-week-14-player-add-player-drop",
        roster_snapshot={
            "provider": "yahoo",
            "league_id": "league-a",
            "rostered_player_ids": ["player-drop"],
            "available_player_ids": ["player-add", "player-other"],
        },
        waiver_deadline_at=NOW + timedelta(days=1),
        now=NOW,
    )

    assert result["status"] == "EVALUATED"
    assert result["ledger_capture"]["status"] == "recorded"
    from app.db.predictions import WaiverDecisionRow

    stored = session.get(WaiverDecisionRow, result["ledger_capture"]["decision_id"])
    assert stored is not None
    assert stored.owner_id == "tenant-a"
    assert stored.league_id == "league-a"
    assert stored.add_player_id == "player-add"
    assert stored.drop_player_id == "player-drop"
    assert stored.add_projected_points == pytest.approx(10.0)
    assert stored.drop_projected_points == pytest.approx(8.8)
    assert stored.evidence_snapshot["optimizer_result"]["expected_full_horizon_delta"] == 5.2
    assert stored.evidence_snapshot["decision_input"]["scenarios"][0]["probability"] == 0.6


def test_blocked_waiver_candidate_is_not_recorded_as_recommendation(session):
    item = decision(
        add_player=player(
            "player-add",
            "RB",
            evidence=[
                WaiverEvidence(
                    category=category,
                    source=f"synthetic-{category}",
                    source_record_id=f"player-add-{category}-1",
                    retrieved_at=NOW - timedelta(minutes=30),
                    state="verified",
                    confidence=0.4 if category == "injury" else 0.9,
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
            ],
        )
    )
    result = evaluate_and_record_waiver_candidate(
        session,
        item,
        pool=make_pool(),
        decision_key="blocked-waiver-candidate",
        roster_snapshot={"rostered_player_ids": ["player-drop"]},
        waiver_deadline_at=NOW + timedelta(days=1),
        now=NOW,
    )

    assert result["status"] == "BLOCK"
    assert result["ledger_capture"] == {
        "status": "not_recorded",
        "reason": "evaluation_blocked",
    }
    from app.db.predictions import WaiverDecisionRow

    assert session.query(WaiverDecisionRow).count() == 0


def test_primary_engine_routes_waiver_recommendation_and_proof_capture(session):
    result = route_and_capture_waiver(
        session,
        decision(),
        pool=make_pool(),
        decision_key="engine-routed-waiver-capture",
        roster_snapshot={"rostered_player_ids": ["player-drop"]},
        waiver_deadline_at=NOW + timedelta(days=1),
        now=NOW,
    )

    assert result["recommendation"] == "add"
    assert result["ledger_capture"]["status"] == "recorded"


def test_optimizer_capture_flows_through_outcome_and_calibration_report(session):
    deadline = NOW + timedelta(days=1)
    result = evaluate_and_record_waiver_candidate(
        session,
        decision(),
        pool=make_pool(),
        decision_key="end-to-end-calibration-proof",
        roster_snapshot={"rostered_player_ids": ["player-drop"]},
        waiver_deadline_at=deadline,
        now=NOW,
    )
    assert result["ledger_capture"]["status"] == "recorded"

    record_waiver_outcome(
        session,
        decision_id=result["ledger_capture"]["decision_id"],
        acquisition_status="acquired",
        acquisition_source="synthetic-yahoo-transaction",
        acquisition_record_id="synthetic-claim-e2e",
        horizon_weeks=2,
        add_actual_points=24,
        drop_actual_points=16,
        add_actual_source="synthetic-official-stats",
        drop_actual_source="synthetic-official-stats",
        add_source_record_id="synthetic-add-week14-15",
        drop_source_record_id="synthetic-drop-week14-15",
        retrieved_at=deadline + timedelta(days=14),
        scored_at=deadline + timedelta(days=14, minutes=5),
    )

    report = waiver_accuracy_report(
        session,
        owner_id="tenant-a",
        season=2026,
        league_id="league-a",
        horizon_weeks=2,
    )

    assert report["decisions"] == 1
    assert report["scored_outcomes"] == 1
    assert report["calibration_sample_size"] == 1
    assert report["mean_predicted_add_win_probability"] == pytest.approx(0.6)
    assert report["observed_add_win_rate"] == 1.0
    assert report["brier_score"] == pytest.approx(0.16)



def test_top_five_waiver_ranker_covers_complete_pool_and_groups_by_position(session):
    pool = make_pool()
    second = decision(
        add_player=player("player-other", "WR"),
        drop_player=player("player-drop", "RB"),
        move_intent="permanent",
        short_term_weeks=1,
    )
    eligibility = {
        player_id: WaiverCandidateEligibility(
            player_id=player_id,
            status="active",
            verified=True,
            source="yahoo-inactives",
            source_record_id=f"status-{player_id}",
            retrieved_at=NOW - timedelta(minutes=10),
            kickoff_at=NOW + timedelta(hours=3),
        )
        for player_id in pool.available_player_ids
    }
    result = rank_waiver_candidates(
        session,
        [decision(), second],
        authenticated_owner_id="tenant-a",
        pool=pool,
        eligibility=eligibility,
        now=NOW,
    )
    assert result["status"] == "evaluated"
    assert result["pool_candidate_count"] == 2
    assert set(result["rankings"]) == {"RB", "WR"}
    assert result["rankings"]["RB"]["temporary"][0]["player_id"] == "player-add"
    assert result["rankings"]["WR"]["permanent"][0]["player_id"] == "player-other"
    assert result["rankings"]["RB"]["temporary"][0]["probability_calibrated"] is False


def test_top_five_waiver_ranker_blocks_incomplete_candidate_coverage(session):
    pool = make_pool()
    eligibility = {
        player_id: WaiverCandidateEligibility(
            player_id=player_id,
            status="active",
            verified=True,
            source="yahoo-inactives",
            source_record_id=f"status-{player_id}",
            retrieved_at=NOW - timedelta(minutes=10),
            kickoff_at=NOW + timedelta(hours=3),
        )
        for player_id in pool.available_player_ids
    }
    result = rank_waiver_candidates(
        session, [decision()], authenticated_owner_id="tenant-a", pool=pool, eligibility=eligibility, now=NOW
    )
    assert result["status"] == "blocked"
    assert any("missing evaluation: player-other" in item for item in result["blockers"])


def test_top_five_waiver_ranker_excludes_played_out_and_bye_players(session):
    pool = make_pool()
    second = decision(
        add_player=player("player-other", "WR"),
        drop_player=player("player-drop", "RB"),
    )
    eligibility = {
        "player-add": WaiverCandidateEligibility(
            player_id="player-add", status="played", verified=True,
            source="yahoo-inactives", source_record_id="status-player-add",
            retrieved_at=NOW - timedelta(minutes=10),
            kickoff_at=NOW - timedelta(minutes=1),
        ),
        "player-other": WaiverCandidateEligibility(
            player_id="player-other", status="bye", verified=True,
            source="yahoo-inactives", source_record_id="status-player-other",
            retrieved_at=NOW - timedelta(minutes=10),
            kickoff_at=NOW + timedelta(days=7),
        ),
    }
    result = rank_waiver_candidates(
        session, [decision(), second], authenticated_owner_id="tenant-a", pool=pool, eligibility=eligibility, now=NOW
    )
    assert result["status"] == "evaluated"
    assert result["ranked_candidate_count"] == 0
    assert {item["reason"] for item in result["excluded_candidates"]} == {"played", "bye"}



def test_top_five_waiver_ranker_rejects_cross_tenant_pool(session):
    pool = make_pool()
    with pytest.raises(PermissionError, match="authenticated owner"):
        rank_waiver_candidates(
            session,
            [decision()],
            authenticated_owner_id="another-tenant",
            pool=pool,
            eligibility={},
            now=NOW,
        )
