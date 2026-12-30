from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.db.base import Base
from app.db.models import (
    LeagueProfileRow,
    LeagueRosterPlayerRow,
    YahooTeamRosterPlayerRow,
    YahooTeamRosterSnapshotRow,
)
from app.db.predictions import ProbabilityForecastRow
import app.services.dna_orchestrator as dna_orchestrator

from app.services.dna_orchestrator import (
    IntelligenceSignal,
    orchestrate_matchup_decision,
    orchestrate_matchup_win_forecast,
    orchestrate_generated_matchup_win_forecast,
)
from app.services.league_truth_gate import (
    DecisionKind,
    DecisionRequest,
    LeagueScope,
    LeagueTruthSnapshot,
)


NOW = datetime(2026, 12, 29, 18, tzinfo=UTC)
SCOPE = LeagueScope(
    owner_id="owner-1",
    provider="yahoo",
    sport="nfl",
    league_id="league-1",
    season=2026,
    team_id="team-8",
)


def truth_snapshot(**overrides):
    values = dict(
        scope=SCOPE,
        retrieved_at=NOW - timedelta(minutes=2),
        verification_state="provider_verified",
        complete=True,
        roster_player_ids=frozenset({"player-a", "player-b"}),
        available_player_ids=frozenset(),
        evidence_times={
            "roster": NOW - timedelta(minutes=2),
            "settings": NOW - timedelta(hours=1),
            "player_news": NOW - timedelta(minutes=2),
        },
        player_status={"player-a": "active", "player-b": "active"},
        scoring_settings_verified=True,
    )
    values.update(overrides)
    return LeagueTruthSnapshot(**values)


def request(**overrides):
    values = dict(
        scope=SCOPE,
        kind=DecisionKind.START_SIT,
        evaluated_at=NOW,
        relevant_player_ids=frozenset({"player-a", "player-b"}),
    )
    values.update(overrides)
    return DecisionRequest(**values)


def candidate(player_id, opponent):
    common = {
        "source": "fixture-provider",
        "source_record_id": f"{player_id}-record",
        "retrieved_at": NOW - timedelta(minutes=5),
        "confidence": 0.9,
    }
    return {
        "player_id": player_id,
        "opponent_team": opponent,
        "usage": {
            **common,
            "player_id": player_id,
            "snap_share": 0.8,
            "route_participation": 0.75,
            "target_share": 0.2,
            "carries_per_game": 4,
            "red_zone_touches_per_game": 1,
            "role": "starter",
        },
        "opponent": {
            **common,
            "team": opponent,
            "pressure_rate": 0.25,
            "sack_rate": 0.07,
            "rush_yards_allowed_per_carry": 4.2,
            "te_yards_allowed_per_route": 1.3,
            "explosive_pass_rate_allowed": 0.1,
            "red_zone_td_rate_allowed": 0.55,
        },
        "availability": {
            **common,
            "player_id": player_id,
            "player_status": "active",
            "quarterback_availability": 1,
            "offensive_line_availability": 1,
            "key_weapon_availability": 1,
            "opponent_front_seven_availability": 1,
            "opponent_secondary_availability": 1,
        },
    }


def scenario_input(**overrides):
    values = {
        "league_id": "league-1",
        "league_configuration_hash": "a" * 64,
        "league_truth_verified": False,
        "league_truth_retrieved_at": NOW - timedelta(minutes=2),
        "scoring_format": "ppr",
        "lineup_slot": "W/R/T",
        "recommended_player_id": "player-a",
        "alternative_player_id": "player-b",
        "recommended_eligibility_verified": True,
        "alternative_eligibility_verified": True,
        "evidence_gate_passed": False,
        "candidate_evidence": [
            candidate("player-a", "BUF"),
            candidate("player-b", "MIA"),
        ],
        "pair_scenarios": [
            {"label": "a-high-b-low", "probability": 0.5, "recommended_points": 20, "alternative_points": 10},
            {"label": "a-low-b-high", "probability": 0.5, "recommended_points": 10, "alternative_points": 20},
        ],
        "team_scenarios": [
            {"label": "win", "probability": 0.6, "team_points": 110, "opponent_points": 100},
            {"label": "loss", "probability": 0.4, "team_points": 95, "opponent_points": 105},
        ],
        "lock_at": NOW + timedelta(hours=2),
        "recommended_kickoff_at": NOW + timedelta(hours=3),
        "alternative_kickoff_at": NOW + timedelta(hours=4),
    }
    values.update(overrides)
    return values


def test_orchestrator_overrides_untrusted_gate_booleans_and_runs_analysis():
    result = orchestrate_matchup_decision(
        truth_snapshot(),
        request(),
        scenario_input(),
        authenticated_owner_id="owner-1",
        now=NOW,
    )
    assert result["status"] == "ready_for_review"
    assert result["truth_gate"]["status"] == "allow_for_review"
    assert result["analysis"]["expected_point_differential"] == 0
    assert result["analysis"]["team_win_probability"] is None
    assert result["analysis"]["team_probability_status"].startswith("withheld")
    assert result["execution"] == "not_performed"


def test_orchestrator_blocks_fixture_or_mismatched_league_truth():
    snapshot = truth_snapshot(verification_state="fixture_unverified")
    result = orchestrate_matchup_decision(snapshot, request(), scenario_input(), authenticated_owner_id="owner-1", now=NOW)
    assert result["status"] == "blocked"
    assert "SNAPSHOT_NOT_PROVIDER_VERIFIED" in result["truth_gate"]["reason_codes"]
    assert result["analysis"] is None


def test_orchestrator_rejects_scenario_from_another_league():
    payload = scenario_input(league_id="other-league")
    with pytest.raises(ValueError, match="does not match"):
        orchestrate_matchup_decision(truth_snapshot(), request(), payload, authenticated_owner_id="owner-1", now=NOW)


def test_orchestrator_rejects_player_not_in_league_decision_scope():
    payload = scenario_input(alternative_player_id="unrelated-player")
    with pytest.raises(ValueError, match="included in the league-truth"):
        orchestrate_matchup_decision(truth_snapshot(), request(), payload, authenticated_owner_id="owner-1", now=NOW)


def test_supplemental_intelligence_is_provenance_only():
    signal = IntelligenceSignal(
        module="impact_graph",
        status="inferred",
        summary="Role opportunity may rise after teammate injury.",
        source="NFL transaction feed",
        source_record_id="transaction-123",
        retrieved_at=NOW - timedelta(minutes=3),
    )
    result = orchestrate_matchup_decision(
        truth_snapshot(), request(), scenario_input(),
        authenticated_owner_id="owner-1",
        now=NOW, intelligence_signals=[signal],
    )
    assert result["analysis"]["intelligence_signals"][0]["effect_on_projection"] == "none"
    assert result["analysis"]["intelligence_signals"][0]["effect_on_probability"] == "none"


def test_orchestrator_rejects_future_dated_intelligence_signal():
    signal = IntelligenceSignal(
        module="weather",
        status="inferred",
        summary="Forecast wind.",
        source="Open-Meteo",
        source_record_id="forecast-1",
        retrieved_at=NOW + timedelta(minutes=1),
    )
    with pytest.raises(ValueError, match="future-dated"):
        orchestrate_matchup_decision(
            truth_snapshot(), request(), scenario_input(),
            authenticated_owner_id="owner-1",
            now=NOW, intelligence_signals=[signal],
        )


def test_team_probability_requires_full_verified_roster_coverage():
    snapshot = truth_snapshot(
        all_teams_complete=True,
        opponent_roster_complete=True,
    )
    result = orchestrate_matchup_decision(
        snapshot, request(), scenario_input(),
        authenticated_owner_id="owner-1",
        now=NOW,
        required_lineup_player_ids=frozenset({"player-a", "player-b"}),
    )
    assert result["analysis"]["team_win_probability"] == 0.6
    assert result["analysis"]["team_probability_status"] == "scenario_estimate_uncalibrated"



def matchup_truth_snapshot(**overrides):
    values = dict(
        scope=SCOPE,
        retrieved_at=NOW - timedelta(minutes=2),
        verification_state="provider_verified",
        complete=True,
        roster_player_ids=frozenset({"u-qb"}),
        available_player_ids=frozenset(),
        evidence_times={
            "roster": NOW - timedelta(minutes=2),
            "settings": NOW - timedelta(minutes=5),
            "player_news": NOW - timedelta(minutes=2),
            "matchup": NOW - timedelta(minutes=2),
            "opponent_roster": NOW - timedelta(minutes=2),
            "schedule": NOW - timedelta(minutes=2),
        },
        player_status={"u-qb": "active", "o-qb": "active"},
        scoring_settings_verified=True,
        opponent_team_id="team-9",
        opponent_roster_player_ids=frozenset({"o-qb"}),
        opponent_eligible_positions={"o-qb": ("QB",)},
        opponent_roster_complete=True,
        schedule_complete=True,
        lineup_lock_at=NOW + timedelta(hours=1),
        matchup_event_cutoff_at=NOW + timedelta(hours=4),
    )
    values.update(overrides)
    return LeagueTruthSnapshot(**values)


def matchup_request(**overrides):
    values = dict(
        scope=SCOPE,
        kind=DecisionKind.MATCHUP,
        evaluated_at=NOW,
        relevant_player_ids=frozenset({"u-qb", "o-qb"}),
    )
    values.update(overrides)
    return DecisionRequest(**values)


def matchup_payload(**overrides):
    values = {
        "league_id": "league-1",
        "league_configuration_hash": "a" * 64,
        "league_truth_verified": False,
        "scoring_format": "ppr",
        "slot_counts": {"QB": 1},
        "user_lineup": {
            "QB": [{
                "player_id": "u-qb",
                "eligible_slots": ["RB"],
                "eligibility_verified": False,
            }]
        },
        "opponent_lineup": {
            "QB": [{
                "player_id": "o-qb",
                "eligible_slots": ["WR"],
                "eligibility_verified": False,
            }]
        },
        "scenarios": [
            {"label": "user-ahead", "probability": 0.6, "player_points": {"u-qb": 25, "o-qb": 20}},
            {"label": "opponent-ahead", "probability": 0.4, "player_points": {"u-qb": 15, "o-qb": 21}},
        ],
        "issued_at": NOW,
        "lock_at": NOW + timedelta(hours=1),
        "event_cutoff_at": NOW + timedelta(hours=4),
    }
    values.update(overrides)
    return values


def matchup_provenance():
    return {
        label: {
            "source": "validated-joint-scenario-engine",
            "source_record_id": f"joint-scenario-{label}",
            "model_version": "joint-outcome-v1",
            "retrieved_at": NOW - timedelta(minutes=1),
            "confidence": 0.9,
        }
        for label in ("user-ahead", "opponent-ahead")
    }


@pytest.fixture
def matchup_session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        session.add(
            LeagueProfileRow(
                owner_id="owner-1",
                provider="yahoo",
                provider_user_id="yahoo-user-1",
                provider_league_id="league-1",
                provider_team_id="team-8",
                season=2026,
                configuration={
                    "roster": {"QB": 1},
                    "scoring_format": "ppr",
                    "_dna": {
                        "verification_source": "authenticated_yahoo_oauth_import",
                        "provider_user_id": "yahoo-user-1",
                        "league_key": "league-1",
                        "team_key": "league-1.t.team-8",
                    },
                },
                configuration_hash="a" * 64,
                verification_state="verified",
                retrieved_at=NOW - timedelta(minutes=5),
            )
        )
        session.add(
            LeagueRosterPlayerRow(
                owner_id="owner-1",
                provider="yahoo",
                provider_user_id="yahoo-user-1",
                provider_league_id="league-1",
                season=2026,
                canonical_player_id="u-qb",
                position="QB",
                eligible_positions=["QB"],
                verification_state="verified",
                source_provider="yahoo",
                source_record_id="yahoo-u-qb",
                retrieved_at=NOW - timedelta(minutes=5),
            )
        )
        session.add_all([
            YahooTeamRosterSnapshotRow(
                owner_id="owner-1", provider="yahoo", provider_user_id="yahoo-user-1",
                provider_league_id="league-1", season=2026, week=16,
                provider_team_id="team-8", provider_team_key="league-1.t.team-8",
                source_provider="yahoo",
                source_record_id="yahoo:authenticated:team-8:week-16",
                retrieved_at=NOW - timedelta(minutes=2),
                completeness_state="authenticated_verified", player_count=1,
            ),
            YahooTeamRosterSnapshotRow(
                owner_id="owner-1", provider="yahoo", provider_user_id="yahoo-user-1",
                provider_league_id="league-1", season=2026, week=16,
                provider_team_id="team-9", provider_team_key="league-1.t.team-9",
                source_provider="yahoo",
                source_record_id="yahoo:authenticated:team-9:week-16",
                retrieved_at=NOW - timedelta(minutes=2),
                completeness_state="authenticated_verified", player_count=1,
            ),
        ])
        session.flush()
        team_snapshots = list(session.scalars(select(YahooTeamRosterSnapshotRow)).all())
        for team_snapshot in team_snapshots:
            player_id = "u-qb" if team_snapshot.provider_team_id == "team-8" else "o-qb"
            session.add(
                YahooTeamRosterPlayerRow(
                    snapshot_id=team_snapshot.id,
                    provider_player_id=f"provider-{player_id}",
                    canonical_player_id=player_id,
                    position="QB",
                    eligible_positions=["QB"],
                    eligibility_state="verified",
                    selected_position="QB",
                    lineup_slot_state="assigned_non_bench_slot",
                    lock_state="unknown",
                )
            )
        session.flush()
        yield session
    engine.dispose()


def run_matchup_forecast(session, *, snapshot=None, request_value=None, matchup=None, provenance=None, **overrides):
    args = {
        "authenticated_owner_id": "owner-1",
        "opponent_team_id": "team-9",
        "week": 16,
        "season_type": "REG",
        "forecast_key": "league-1-team-8-team-9-2026-w16",
        "event_definition_version": "provider-matchup-win-v1",
        "event_description": "team-8 finishes with more league-scored points than team-9",
        "scenario_provenance": matchup_provenance(),
        "now": NOW,
    }
    if provenance is not None:
        args["scenario_provenance"] = provenance
    args.update(overrides)
    return orchestrate_matchup_win_forecast(
        session,
        snapshot or matchup_truth_snapshot(),
        request_value or matchup_request(),
        matchup or matchup_payload(),
        **args,
    )


def test_matchup_orchestrator_persists_complete_uncalibrated_win_forecast(matchup_session):
    result = run_matchup_forecast(matchup_session)
    assert result["status"] == "ready_for_review"
    assert result["analysis"]["user_win_probability"] == 0.6
    assert result["analysis"]["tie_probability"] == 0
    assert result["analysis"]["is_calibrated"] is False
    assert result["analysis"]["calibration_status"] == "uncalibrated"
    assert result["forecast"]["status"] == "persisted_immutable_pregame_forecast"
    row = matchup_session.scalar(
        select(ProbabilityForecastRow).where(ProbabilityForecastRow.id == result["forecast"]["id"])
    )
    assert row is not None
    assert row.event_type == "matchup_win"
    assert row.probability == 0.6
    assert row.owner_id == "owner-1"
    assert row.league_id == "league-1"


def test_matchup_orchestrator_blocks_incomplete_opponent_truth_without_forecast(matchup_session):
    snapshot = matchup_truth_snapshot(opponent_roster_complete=False)
    result = run_matchup_forecast(matchup_session, snapshot=snapshot)
    assert result["status"] == "blocked"
    assert "OPPONENT_ROSTER_INCOMPLETE" in result["truth_gate"]["reason_codes"]
    assert matchup_session.query(ProbabilityForecastRow).count() == 0


def test_matchup_orchestrator_rejects_unverified_provider_slot_assignment_mismatch(matchup_session):
    payload = matchup_payload(slot_counts={"QB": 2})
    with pytest.raises(ValueError, match="lineup slots do not match"):
        run_matchup_forecast(matchup_session, matchup=payload)
    assert matchup_session.query(ProbabilityForecastRow).count() == 0


def test_matchup_orchestrator_rejects_wrong_opponent_or_stale_scenario_provenance(matchup_session):
    with pytest.raises(ValueError, match="does not match the provider-verified"):
        run_matchup_forecast(matchup_session, opponent_team_id="team-10")
    provenance = matchup_provenance()
    provenance["user-ahead"]["retrieved_at"] = NOW - timedelta(hours=7)
    with pytest.raises(ValueError, match="stale or future-dated"):
        run_matchup_forecast(matchup_session, provenance=provenance)
    assert matchup_session.query(ProbabilityForecastRow).count() == 0


def test_matchup_orchestrator_rejects_missing_joint_scenario_provenance(matchup_session):
    provenance = matchup_provenance()
    provenance.pop("opponent-ahead")
    with pytest.raises(ValueError, match="exactly one provenance"):
        run_matchup_forecast(matchup_session, provenance=provenance)
    assert matchup_session.query(ProbabilityForecastRow).count() == 0



def test_matchup_orchestrator_blocks_ruled_out_player_before_forecast(matchup_session):
    snapshot = matchup_truth_snapshot(player_status={"u-qb": "out", "o-qb": "active"})
    result = run_matchup_forecast(matchup_session, snapshot=snapshot)
    assert result["status"] == "blocked"
    assert "PLAYER_NOT_STARTABLE_u-qb_OUT" in result["truth_gate"]["reason_codes"]
    assert matchup_session.query(ProbabilityForecastRow).count() == 0


def test_matchup_orchestrator_rejects_configuration_hash_mismatch(matchup_session):
    payload = matchup_payload(league_configuration_hash="b" * 64)
    with pytest.raises(ValueError, match="configuration hash"):
        run_matchup_forecast(matchup_session, matchup=payload)
    assert matchup_session.query(ProbabilityForecastRow).count() == 0


def test_matchup_orchestrator_rejects_opponent_slot_without_provider_eligibility(matchup_session):
    opponent_row = matchup_session.scalar(
        select(YahooTeamRosterPlayerRow).where(YahooTeamRosterPlayerRow.canonical_player_id == "o-qb")
    )
    opponent_row.eligible_positions = ["RB"]
    snapshot = matchup_truth_snapshot(opponent_eligible_positions={"o-qb": ("RB",)})
    with pytest.raises(ValueError, match="not provider-eligible"):
        run_matchup_forecast(matchup_session, snapshot=snapshot)
    assert matchup_session.query(ProbabilityForecastRow).count() == 0


def test_matchup_orchestrator_rejects_forged_opponent_eligibility_snapshot(matchup_session):
    snapshot = matchup_truth_snapshot(opponent_eligible_positions={"o-qb": ("RB",)})
    with pytest.raises(ValueError, match="does not match authenticated Yahoo"):
        run_matchup_forecast(matchup_session, snapshot=snapshot)
    assert matchup_session.query(ProbabilityForecastRow).count() == 0



def test_start_sit_orchestrator_rejects_cross_tenant_scope():
    with pytest.raises(PermissionError, match="authenticated owner"):
        orchestrate_matchup_decision(
            truth_snapshot(),
            request(),
            scenario_input(),
            authenticated_owner_id="different-owner",
            now=NOW,
        )


def test_matchup_orchestrator_rejects_cross_tenant_scope(matchup_session):
    with pytest.raises(PermissionError, match="authenticated owner"):
        run_matchup_forecast(
            matchup_session,
            authenticated_owner_id="different-owner",
        )
    assert matchup_session.query(ProbabilityForecastRow).count() == 0



def test_generated_joint_scenarios_flow_through_central_matchup_forecast(monkeypatch):
    generated = {
        "matchup": object(),
        "scenario_provenance": {"environment:0001": {"source": "trusted-model"}},
        "generation": {
            "model_version": "dna-joint-scenario-generator-v1",
            "scenario_count": 1,
            "calibrated": False,
        },
    }
    captured = {}

    monkeypatch.setattr(
        dna_orchestrator,
        "generate_joint_matchup_scenarios",
        lambda request, now=None: generated,
    )

    def fake_orchestrator(session, snapshot, request, matchup, **kwargs):
        captured["matchup"] = matchup
        captured["kwargs"] = kwargs
        return {"status": "ready_for_review", "execution": "not_performed"}

    monkeypatch.setattr(
        dna_orchestrator,
        "orchestrate_matchup_win_forecast",
        fake_orchestrator,
    )
    result = orchestrate_generated_matchup_win_forecast(
        None,
        None,
        None,
        {},
        authenticated_owner_id="owner-1",
        opponent_team_id="opponent-1",
        week=16,
        season_type="REG",
        forecast_key="matchup:week-16",
        event_definition_version="matchup-win-v1",
        event_description="User team wins the matchup",
        now=NOW,
    )
    assert captured["matchup"] is generated["matchup"]
    assert captured["kwargs"]["scenario_provenance"] == generated["scenario_provenance"]
    assert result["scenario_generation"]["calibrated"] is False
    assert result["execution"] == "not_performed"
