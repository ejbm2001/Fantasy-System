import pytest

from dna.yahoo_live_snapshot_bridge import build_flaim_yahoo_live_snapshot

AS_OF = "2026-12-18T11:00:00Z"


def player(pid, name="Player", pos="RB"):
    return {"playerId": pid, "name": name, "position": pos, "slot": "BN", "proTeam": "NFL"}


def bundle(league_id="131831", team_id="8"):
    key = f"470.l.{league_id}"
    teams = [
        {"teamId": f"{key}.t.{i}", "teamName": f"Team {i}", "ownerName": f"Owner {i}",
         "players": [player(f"{i}-player")]}
        for i in range(1, 13)
    ]
    own = next(t for t in teams if t["teamId"].endswith(f".t.{team_id}"))
    return {
        "league_id": league_id,
        "season": 2026,
        "retrieved_at": AS_OF,
        "league_info": {"success": True, "data": {"leagueId": key, "name": "Test League", "numTeams": 12}},
        "own_roster": {"success": True, "data": {"leagueId": key, "teamId": own["teamId"], "players": own["players"]}},
        "all_teams": {"success": True, "data": {"leagueId": key, "complete": True, "teams": teams}},
        "available_players": {"success": True, "data": {"leagueId": key, "freeAgents": [
            {"id": "free-1", "name": "Free Player", "position": "WR", "acquisitionState": "free_agent"}
        ]}},
        "standings": {"success": True, "data": {"leagueId": key, "standings": [{"rank": "1"}]}},
    }


def build(**overrides):
    values = bundle()
    values.update(overrides)
    return build_flaim_yahoo_live_snapshot(**values)


def test_builds_import_unverified_read_only_snapshot():
    result = build()
    assert result["verification_state"] == "imported_unverified"
    assert result["read_only"] is True
    assert result["league_id"] == "131831"
    assert result["team_id"] == "8"
    assert len(result["teams"]) == 12
    assert result["all_teams_complete"] is True
    assert result["available_players"][0]["acquisition_state"] == "free_agent"


def test_second_league_uses_its_own_fixed_team_identity():
    values = bundle("1308208", "2")
    result = build_flaim_yahoo_live_snapshot(**values)
    assert result["league_id"] == "1308208"
    assert result["team_id"] == "2"
    assert result["league_key"] == "470.l.1308208"



def test_accepts_actual_flaim_yahoo_team_key_and_selected_position_shape():
    values = bundle()
    own = values["own_roster"]["data"]
    own["teamKey"] = own.pop("teamId")
    own.pop("leagueId")
    for p in own["players"]:
        p["selectedPosition"] = p.pop("slot")
    result = build_flaim_yahoo_live_snapshot(**values)
    assert result["team_id"] == "8"
    assert result["owned_roster"][0]["lineup_slot"] == "BN"


def test_rejects_cross_league_snapshot():
    values = bundle()
    values["all_teams"]["data"]["leagueId"] = "470.l.1308208"
    with pytest.raises(ValueError, match="league identity"):
        build_flaim_yahoo_live_snapshot(**values)


def test_rejects_incomplete_all_team_roster():
    values = bundle()
    values["all_teams"]["data"]["complete"] = False
    with pytest.raises(ValueError, match="incomplete"):
        build_flaim_yahoo_live_snapshot(**values)


def test_rejects_owned_roster_mismatch():
    values = bundle()
    values["own_roster"]["data"]["teamId"] = "470.l.131831.t.7"
    with pytest.raises(ValueError, match="team ID"):
        build_flaim_yahoo_live_snapshot(**values)


def test_rejects_duplicate_player_across_teams():
    values = bundle()
    values["all_teams"]["data"]["teams"][1]["players"] = [player("1-player")]
    with pytest.raises(ValueError, match="multiple team rosters"):
        build_flaim_yahoo_live_snapshot(**values)


def test_rejects_rostered_player_claimed_available():
    values = bundle()
    values["available_players"]["data"]["freeAgents"][0]["id"] = "1-player"
    with pytest.raises(ValueError, match="rostered player"):
        build_flaim_yahoo_live_snapshot(**values)


def test_rejects_naive_timestamp():
    values = bundle()
    values["retrieved_at"] = "2026-12-18T11:00:00"
    with pytest.raises(ValueError, match="timezone"):
        build_flaim_yahoo_live_snapshot(**values)


def test_rejects_unknown_league_target():
    values = bundle("999999", "8")
    with pytest.raises(ValueError, match="allowlist"):
        build_flaim_yahoo_live_snapshot(**values)
