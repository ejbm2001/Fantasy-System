from datetime import UTC, datetime, timedelta

from app.services.dna_orchestrator import orchestrate_open_pool_lineup
from app.services.open_pool_lineup_optimizer import (
    EvidenceRecord,
    LineupSlot,
    OpenPoolLineupRequest,
    PlayerOption,
    RoleScenario,
    optimize_open_pool_lineup,
)

NOW = datetime(2026, 12, 30, 17, tzinfo=UTC)


def evidence(player_id):
    return tuple(
        EvidenceRecord(
            category=category,
            source=f"verified-{category}",
            source_record_id=f"{player_id}-{category}",
            retrieved_at=NOW - timedelta(minutes=5),
        )
        for category in ("projection", "availability", "role", "injury", "game_status")
    )


def player(
    player_id,
    name,
    position,
    points,
    *,
    availability="rostered",
    status="active",
    eligible=None,
    scenarios=(),
    droppable=True,
    kickoff_at=None,
):
    return PlayerOption(
        player_id=player_id,
        name=name,
        position=position,
        eligible_positions=tuple(eligible or (position,)),
        availability=availability,
        game_status=status,
        projected_points=points,
        retrieved_at=NOW - timedelta(minutes=5),
        kickoff_at=kickoff_at or NOW + timedelta(days=4),
        source="provider-and-projection-feed",
        source_record_id=f"snapshot-{player_id}",
        evidence=evidence(player_id),
        role_scenarios=tuple(scenarios),
        droppable=droppable,
    )


def request(**overrides):
    values = dict(
        owner_id="owner-1",
        provider="yahoo",
        league_id="league-1",
        season=2026,
        week=17,
        checked_at=NOW,
        league_configuration_hash="a" * 64,
        roster_snapshot_complete=True,
        roster_snapshot_id="roster-snapshot-17",
        roster_source="yahoo",
        roster_retrieved_at=NOW - timedelta(minutes=5),
        free_agent_pool_complete=True,
        free_agent_pool_snapshot_id="free-agent-pool-17",
        free_agent_pool_source="yahoo",
        free_agent_pool_retrieved_at=NOW - timedelta(minutes=5),
        league_settings_verified=True,
        league_settings_source="yahoo",
        league_settings_record_id="settings-17",
        league_settings_retrieved_at=NOW - timedelta(minutes=5),
        lineup_slots_complete=True,
        roster=(
            player("my-wr1", "Starter One", "WR", 18),
            player("my-wr2", "Starter Two", "WR", 13),
            player("my-rb1", "Starter RB", "RB", 15),
            player("bench-wr", "Bench WR", "WR", 7),
            player("bench-def", "Backup DEF", "DEF", 2),
        ),
        available_players=(
            player("fa-wr1", "Available WR One", "WR", 17, availability="available"),
            player("fa-wr2", "Available WR Two", "WR", 14, availability="available"),
            player("fa-rb1", "Available RB One", "RB", 12, availability="available"),
            player("fa-out", "Ruled Out", "WR", 25, availability="available", status="out"),
        ),
        lineup_slots=(
            LineupSlot("WR1", ("WR",), "my-wr1"),
            LineupSlot("WR2", ("WR",), "my-wr2"),
            LineupSlot("RB1", ("RB",), "my-rb1"),
        ),
    )
    values.update(overrides)
    return OpenPoolLineupRequest(**values)


def test_ranks_free_agent_pool_before_comparing_to_every_rostered_player():
    result = optimize_open_pool_lineup(request())
    assert result["status"] == "evaluated"
    assert [p["player_id"] for p in result["best_two_available_by_position"]["WR"]] == [
        "fa-wr1", "fa-wr2",
    ]
    wr_comparisons = [
        row for row in result["comparisons_to_current_roster"]
        if row["available_player_id"] == "fa-wr1"
    ]
    assert {row["current_player_id"] for row in wr_comparisons} == {
        "my-wr1", "my-wr2", "bench-wr",
    }
    assert result["recommendations"][0]["available_player_id"] == "fa-wr1"
    assert result["recommendations"][0]["suggested_action"] == "consider_add_and_start"
    assert result["recommendations"][0]["drop_candidate"]["player_id"] == "bench-def"
    assert result["execution"] == "not_performed"


def test_role_scenarios_change_candidate_rank_and_are_reported():
    conditional = player(
        "conditional-wr",
        "Role-Dependent WR",
        "WR",
        0,
        availability="available",
        scenarios=(
            RoleScenario(
                "teammates_out", 0.5, 20, "both key receivers inactive",
                "injury-report", "out-scenario", NOW - timedelta(minutes=5),
            ),
            RoleScenario(
                "teammate_returns", 0.5, 8, "slot competitor returns",
                "injury-report", "return-scenario", NOW - timedelta(minutes=5),
            ),
        ),
    )
    pool = (
        conditional,
        player("steady-wr", "Steady WR", "WR", 13, availability="available"),
    )
    result = optimize_open_pool_lineup(request(available_players=pool))
    top = result["best_two_available_by_position"]["WR"]
    assert top[0]["player_id"] == "conditional-wr"
    assert top[0]["expected_weekly_points"] == 14
    assert len(top[0]["role_scenarios"]) == 2


def test_unknown_player_status_withholds_full_pool_recommendations():
    unknown = player(
        "fa-unknown", "Unknown Status", "WR", 30,
        availability="available", status="unknown",
    )
    result = optimize_open_pool_lineup(request(available_players=(unknown,)))
    assert result["status"] == "partial"
    assert result["recommendations"] == []
    assert "game status is unknown" in result["blockers"][0]


def test_incomplete_available_pool_blocks_ranking():
    result = optimize_open_pool_lineup(request(free_agent_pool_complete=False))
    assert result["status"] == "blocked"
    assert result["best_two_available_by_position"] == {}
    assert "complete provider-verified free-agent pool is required" in result["blockers"]


def test_player_with_stale_injury_evidence_blocks_unsafe_ranking():
    stale = player("fa-stale", "Stale WR", "WR", 30, availability="available")
    stale_evidence = tuple(
        EvidenceRecord(
            category=record.category,
            source=record.source,
            source_record_id=record.source_record_id,
            retrieved_at=NOW - timedelta(hours=5) if record.category == "injury" else record.retrieved_at,
        )
        for record in stale.evidence
    )
    stale = PlayerOption(**{**stale.__dict__, "evidence": stale_evidence})
    result = optimize_open_pool_lineup(request(available_players=(stale,)))
    assert result["status"] == "blocked"
    assert any("injury evidence is stale" in item for item in result["blockers"])


def test_candidate_must_be_provider_confirmed_available():
    rostered = player("fa-wr1", "Not Actually Available", "WR", 30)
    try:
        optimize_open_pool_lineup(request(available_players=(rostered,)))
    except ValueError as exc:
        assert "provider-confirmed available" in str(exc)
    else:
        raise AssertionError("rostered player was accepted as a free agent")



def test_central_orchestrator_enforces_authenticated_owner_and_review_only():
    payload = request()
    result = orchestrate_open_pool_lineup(
        payload,
        authenticated_owner_id="owner-1",
    )
    assert result["status"] == "evaluated"
    assert result["orchestrator_version"] == "dna-central-orchestrator-v1"
    assert result["decision_authority"] == "human_review_required"
    assert result["execution"] == "not_performed"


def test_central_orchestrator_rejects_cross_tenant_lineup_request():
    payload = request(owner_id="other-owner")
    try:
        orchestrate_open_pool_lineup(payload, authenticated_owner_id="owner-1")
    except PermissionError as exc:
        assert "authenticated owner" in str(exc)
    else:
        raise AssertionError("cross-tenant lineup request was not rejected")



def test_candidate_that_only_beats_bench_is_not_recommended_as_a_starter():
    available = player(
        "fa-wr-low", "Low Projection WR", "WR", 9,
        availability="available",
    )
    result = optimize_open_pool_lineup(request(available_players=(available,)))
    assert result["status"] == "evaluated"
    assert result["recommendations"] == []
    comparisons = [
        row for row in result["comparisons_to_current_roster"]
        if row["available_player_id"] == "fa-wr-low"
    ]
    assert any(row["current_player_id"] == "bench-wr" for row in comparisons)
    assert all(
        row["current_roster_role"] == "bench"
        for row in comparisons if row["current_player_id"] == "bench-wr"
    )



def test_later_kickoff_candidate_preserves_a_late_swap_window():
    starter = player(
        "my-wr1", "Questionable Early Starter", "WR", 0,
        status="questionable",
        kickoff_at=datetime(2027, 1, 3, 18, 0, tzinfo=UTC),
    )
    later_backup = player(
        "fa-late", "Later Backup", "WR", 18,
        availability="available",
        kickoff_at=datetime(2027, 1, 3, 21, 25, tzinfo=UTC),
    )
    earlier_backup = player(
        "fa-early", "Earlier Backup", "WR", 17,
        availability="available",
        kickoff_at=datetime(2027, 1, 3, 1, 0, tzinfo=UTC),
    )
    base = request()
    roster = tuple(
        starter if item.player_id == "my-wr1" else item
        for item in base.roster
    )
    result = optimize_open_pool_lineup(
        request(roster=roster, available_players=(later_backup, earlier_backup))
    )
    late_comparison = next(
        row for row in result["comparisons_to_current_roster"]
        if row["available_player_id"] == "fa-late"
        and row["current_player_id"] == "my-wr1"
    )
    early_comparison = next(
        row for row in result["comparisons_to_current_roster"]
        if row["available_player_id"] == "fa-early"
        and row["current_player_id"] == "my-wr1"
    )
    assert late_comparison["late_swap_eligible"] is True
    assert early_comparison["late_swap_eligible"] is False


def test_locked_starter_cannot_be_replaced_after_kickoff():
    locked_starter = player(
        "my-wr1", "Already Locked", "WR", 0,
        status="played",
        kickoff_at=NOW - timedelta(minutes=1),
    )
    base = request()
    roster = tuple(
        locked_starter if item.player_id == "my-wr1" else item
        for item in base.roster
    )
    result = optimize_open_pool_lineup(
        request(
            roster=roster,
            available_players=(
                player(
                    "fa-wr1", "High Projection WR", "WR", 30,
                    availability="available",
                ),
            ),
            lineup_slots=(LineupSlot("WR1", ("WR",), "my-wr1"),),
        )
    )
    assert result["recommendations"] == []
    assert any(
        row["comparison_status"] == "all_eligible_starters_locked"
        for row in result["comparisons_to_current_starters"]
    )
