from datetime import UTC, datetime, timedelta

import pytest

from app.services.league_truth_gate import (
    DecisionKind,
    DecisionRequest,
    LeagueScope,
    LeagueTruthSnapshot,
    TruthGateStatus,
    evaluate_league_truth,
)

NOW = datetime(2026, 12, 18, 17, 0, tzinfo=UTC)
SCOPE = LeagueScope("owner-1", "yahoo", "nfl", "131831", 2026, "8")


def snapshot(**changes):
    values = {
        "scope": SCOPE,
        "retrieved_at": NOW,
        "verification_state": "provider_verified",
        "complete": True,
        "roster_player_ids": frozenset({"roster-1", "roster-2"}),
        "available_player_ids": frozenset({"free-1"}),
        "acquisition_states": {"free-1": "free_agent"},
        "evidence_times": {
            "roster": NOW - timedelta(minutes=2),
            "availability": NOW - timedelta(minutes=2),
            "settings": NOW - timedelta(hours=1),
            "player_news": NOW - timedelta(minutes=2),
            "matchup": NOW - timedelta(minutes=10),
            "opponent_roster": NOW - timedelta(minutes=10),
            "standings": NOW - timedelta(minutes=10),
            "schedule": NOW - timedelta(hours=1),
        },
        "player_status": {"roster-1": "active", "roster-2": "active", "free-1": "active"},
        "all_teams_complete": True,
        "opponent_roster_complete": True,
        "standings_complete": True,
        "schedule_complete": True,
        "scoring_settings_verified": True,
    }
    values.update(changes)
    return LeagueTruthSnapshot(**values)


def request(kind=DecisionKind.START_SIT, **changes):
    values = {
        "scope": SCOPE,
        "kind": kind,
        "evaluated_at": NOW,
        "relevant_player_ids": frozenset({"roster-1"}),
    }
    values.update(changes)
    return DecisionRequest(**values)


def test_current_verified_same_league_snapshot_allows_review():
    result = evaluate_league_truth(snapshot(), request())
    assert result.status == TruthGateStatus.ALLOW_FOR_REVIEW
    assert result.reason_codes == ()
    assert len(result.snapshot_id) == 64


@pytest.mark.parametrize(
    ("field", "value", "reason"),
    [
        ("owner_id", "owner-2", "SCOPE_MISMATCH_OWNER_ID"),
        ("provider", "espn", "SCOPE_MISMATCH_PROVIDER"),
        ("sport", "nba", "SCOPE_MISMATCH_SPORT"),
        ("league_id", "1308208", "SCOPE_MISMATCH_LEAGUE_ID"),
        ("season", 2025, "SCOPE_MISMATCH_SEASON"),
        ("team_id", "2", "SCOPE_MISMATCH_TEAM_ID"),
    ],
)
def test_each_scope_dimension_is_mandatory(field, value, reason):
    wrong = LeagueScope(**{**SCOPE.__dict__, field: value})
    result = evaluate_league_truth(snapshot(), request(scope=wrong))
    assert result.status == TruthGateStatus.BLOCKED
    assert reason in result.reason_codes


def test_imported_unverified_snapshot_is_blocked():
    result = evaluate_league_truth(snapshot(verification_state="imported_unverified"), request())
    assert "SNAPSHOT_NOT_PROVIDER_VERIFIED" in result.reason_codes


def test_incomplete_roster_is_blocked():
    result = evaluate_league_truth(snapshot(complete=False), request())
    assert "ROSTER_SNAPSHOT_INCOMPLETE" in result.reason_codes


@pytest.mark.parametrize(
    ("category", "age", "reason", "kind"),
    [
        ("roster", timedelta(minutes=16), "STALE_ROSTER_EVIDENCE", DecisionKind.START_SIT),
        ("availability", timedelta(minutes=16), "STALE_AVAILABILITY_EVIDENCE", DecisionKind.ADD_DROP),
        ("settings", timedelta(hours=25), "STALE_SETTINGS_EVIDENCE", DecisionKind.START_SIT),
        ("player_news", timedelta(minutes=16), "STALE_PLAYER_NEWS_EVIDENCE", DecisionKind.START_SIT),
        ("matchup", timedelta(minutes=61), "STALE_MATCHUP_EVIDENCE", DecisionKind.PLAYOFF),
        ("opponent_roster", timedelta(minutes=61), "STALE_OPPONENT_ROSTER_EVIDENCE", DecisionKind.PLAYOFF),
        ("standings", timedelta(minutes=61), "STALE_STANDINGS_EVIDENCE", DecisionKind.PLAYOFF),
    ],
)
def test_stale_required_evidence_is_blocked(category, age, reason, kind):
    times = dict(snapshot().evidence_times)
    times[category] = NOW - age
    result = evaluate_league_truth(snapshot(evidence_times=times), request(kind))
    assert reason in result.reason_codes


def test_missing_timestamp_is_blocked():
    times = dict(snapshot().evidence_times)
    del times["roster"]
    result = evaluate_league_truth(snapshot(evidence_times=times), request())
    assert "MISSING_ROSTER_TIMESTAMP" in result.reason_codes


def test_future_timestamp_is_blocked():
    times = dict(snapshot().evidence_times)
    times["roster"] = NOW + timedelta(seconds=1)
    result = evaluate_league_truth(snapshot(evidence_times=times), request())
    assert "FUTURE_ROSTER_EVIDENCE" in result.reason_codes


def test_unknown_scoring_configuration_is_blocked():
    result = evaluate_league_truth(snapshot(scoring_settings_verified=False), request())
    assert "SCORING_SETTINGS_UNVERIFIED" in result.reason_codes


def test_playoff_decision_requires_complete_opponent_standings_and_schedule():
    result = evaluate_league_truth(
        snapshot(opponent_roster_complete=False, standings_complete=False),
        request(DecisionKind.PLAYOFF),
    )
    assert "OPPONENT_ROSTER_INCOMPLETE" in result.reason_codes
    assert "STANDINGS_INCOMPLETE" in result.reason_codes


def test_add_drop_requires_same_league_available_player_and_rostered_drop():
    req = request(
        DecisionKind.ADD_DROP,
        relevant_player_ids=frozenset({"free-1", "roster-2"}),
        add_player_id="free-1",
        drop_player_id="roster-2",
    )
    assert evaluate_league_truth(snapshot(), req).status == TruthGateStatus.ALLOW_FOR_REVIEW


def test_player_not_in_available_pool_is_blocked():
    req = request(
        DecisionKind.ADD_DROP,
        relevant_player_ids=frozenset({"not-available", "roster-2"}),
        add_player_id="not-available",
        drop_player_id="roster-2",
    )
    result = evaluate_league_truth(snapshot(), req)
    assert "ADD_PLAYER_NOT_IN_SAME_LEAGUE_AVAILABLE_POOL" in result.reason_codes


def test_unknown_acquisition_state_is_blocked():
    states = {"free-1": "unknown"}
    req = request(
        DecisionKind.ADD_DROP,
        relevant_player_ids=frozenset({"free-1", "roster-2"}),
        add_player_id="free-1",
        drop_player_id="roster-2",
    )
    result = evaluate_league_truth(snapshot(acquisition_states=states), req)
    assert "ADD_PLAYER_ACQUISITION_STATE_UNKNOWN_OR_INVALID" in result.reason_codes


def test_drop_candidate_must_be_on_current_user_roster():
    req = request(
        DecisionKind.ADD_DROP,
        relevant_player_ids=frozenset({"free-1", "other-team-player"}),
        add_player_id="free-1",
        drop_player_id="other-team-player",
    )
    result = evaluate_league_truth(snapshot(), req)
    assert "DROP_PLAYER_NOT_ON_CURRENT_USER_ROSTER" in result.reason_codes


def test_rostered_player_cannot_be_claimed_available():
    snap = snapshot(available_player_ids=frozenset({"roster-1"}))
    req = request(
        DecisionKind.ADD_DROP,
        relevant_player_ids=frozenset({"roster-1", "roster-2"}),
        add_player_id="roster-1",
        drop_player_id="roster-2",
    )
    result = evaluate_league_truth(snap, req)
    assert "ADD_PLAYER_ALREADY_ROSTERED" in result.reason_codes


@pytest.mark.parametrize("status", ["injured_reserve", "inactive", "bye"])
def test_non_startable_player_is_blocked(status):
    result = evaluate_league_truth(
        snapshot(player_status={"roster-1": status}), request()
    )
    assert f"PLAYER_NOT_STARTABLE_roster-1_{status.upper()}" in result.reason_codes


def test_unknown_player_status_is_blocked():
    result = evaluate_league_truth(
        snapshot(player_status={"roster-1": "unknown"}), request()
    )
    assert "PLAYER_STATUS_UNKNOWN_roster-1" in result.reason_codes


def test_conflicting_player_identity_or_status_is_blocked():
    result = evaluate_league_truth(
        snapshot(player_conflicts=frozenset({"roster-1"})), request()
    )
    assert "PLAYER_EVIDENCE_CONFLICT_roster-1" in result.reason_codes


def test_consistency_pass_blocks_unrepresented_player():
    result = evaluate_league_truth(
        snapshot(), request(relevant_player_ids=frozenset({"not-in-snapshot"}))
    )
    assert "PLAYER_NOT_IN_DECISION_SNAPSHOT_not-in-snapshot" in result.reason_codes


def test_naive_evaluation_timestamp_is_rejected():
    with pytest.raises(ValueError, match="timezone"):
        evaluate_league_truth(
            snapshot(), request(evaluated_at=datetime(2026, 12, 18, 17, 0))
        )


def test_allowed_snapshot_digest_changes_when_roster_changes():
    first = evaluate_league_truth(snapshot(), request())
    second = evaluate_league_truth(
        snapshot(roster_player_ids=frozenset({"roster-1", "roster-3"})), request()
    )
    assert first.snapshot_id != second.snapshot_id


def test_blocked_decision_has_no_snapshot_authorization_id():
    result = evaluate_league_truth(
        snapshot(verification_state="imported_unverified"), request()
    )
    assert result.status == TruthGateStatus.BLOCKED
    assert result.snapshot_id is None
