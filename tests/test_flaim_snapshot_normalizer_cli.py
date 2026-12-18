import json
import sys

import pytest

from scripts.normalize_flaim_yahoo_snapshot import main, normalize_export


def raw_export(league_id="131831"):
    team_id = "8" if league_id == "131831" else "2"
    league_name = "Return of the Masters" if league_id == "131831" else "House of Pain"
    teams = [
        {
            "teamId": str(index),
            "teamName": f"Team {index}",
            "players": [
                {
                    "playerId": f"player-{index}",
                    "name": f"Player {index}",
                    "position": "RB",
                    "slot": "BN",
                }
            ],
        }
        for index in range(1, 13)
    ]
    owned = next(team["players"] for team in teams if team["teamId"] == team_id)
    return {
        "league_id": league_id,
        "season": 2026,
        "retrieved_at": "2026-12-18T12:00:00+00:00",
        "league_info": {
            "success": True,
            "data": {
                "leagueId": league_id,
                "leagueKey": f"470.l.{league_id}",
                "name": league_name,
                "numTeams": 12,
            },
        },
        "own_roster": {
            "success": True,
            "data": {
                "teamId": team_id,
                "teamKey": f"470.l.{league_id}.t.{team_id}",
                "players": owned,
            },
        },
        "all_teams": {
            "success": True,
            "data": {
                "leagueId": league_id,
                "complete": True,
                "teams": teams,
            },
        },
        "available_players": {
            "success": True,
            "data": {
                "leagueId": league_id,
                "freeAgents": [
                    {
                        "id": "available-1",
                        "name": "Available Player",
                        "position": "WR",
                        "acquisitionState": "free_agent",
                    }
                ],
            },
        },
        "standings": {
            "success": True,
            "data": {"leagueId": league_id, "standings": [{"rank": 1}]},
        },
    }


def test_normalizer_cli_writes_only_normalized_imported_unverified_snapshot(tmp_path, monkeypatch, capsys):
    source = tmp_path / "flaim-export.json"
    destination = tmp_path / "normalized.json"
    source.write_text(json.dumps(raw_export()), encoding="utf-8")
    monkeypatch.setattr(
        sys,
        "argv",
        ["normalize_flaim_yahoo_snapshot.py", "--input", str(source), "--output", str(destination)],
    )

    main()

    snapshot = json.loads(destination.read_text(encoding="utf-8"))
    assert snapshot["league_id"] == "131831"
    assert snapshot["team_id"] == "8"
    assert snapshot["verification_state"] == "imported_unverified"
    assert snapshot["read_only"] is True
    assert "Return of the Masters" in capsys.readouterr().out


def test_normalizer_rejects_cross_league_export():
    export = raw_export("1308208")
    export["own_roster"]["data"]["teamKey"] = "470.l.131831.t.8"
    with pytest.raises(ValueError, match="league identity"):
        normalize_export(export)
