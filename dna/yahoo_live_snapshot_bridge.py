"""Validate and package read-only Yahoo league snapshots obtained through Flaim.

Flaim is an authorized connected-data bridge, not D.N.A.'s Yahoo OAuth client.
Snapshots produced here are explicitly imported_unverified and must not satisfy
D.N.A.'s authenticated-Yahoo lineup or transaction safety gates.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any


TARGETS = {
    "131831": {"league_key": "470.l.131831", "league_name": "Return of the Masters", "team_id": "8", "team_name": "BRUNO BOYS"},
    "1308208": {"league_key": "470.l.1308208", "league_name": "House of Pain", "team_id": "2", "team_name": "Orange Crush"},
}


def _data(payload: dict[str, Any], label: str) -> dict[str, Any]:
    if not isinstance(payload, dict) or payload.get("success") is not True:
        raise ValueError(f"{label} snapshot did not report success")
    value = payload.get("data", payload)
    if not isinstance(value, dict):
        raise ValueError(f"{label} snapshot data must be an object")
    return value


def _id(value: Any) -> str:
    text = str(value or "").strip()
    if text.startswith("470.l.") and ".t." in text:
        return text.rsplit(".t.", 1)[-1]
    if text.startswith("470.l."):
        return text.rsplit(".", 1)[-1]
    return text


def _league_id(value: Any) -> str:
    text = str(value or "").strip()
    if ".t." in text:
        text = text.split(".t.", 1)[0]
    return _id(text)


def _assert_league_identity(data: dict[str, Any], league_id: str, label: str) -> None:
    candidates = [
        data.get("leagueId"), data.get("league_id"), data.get("leagueKey"),
        data.get("league_key"), data.get("league_key_id"), data.get("teamKey"),
        data.get("team_key"),
    ]
    if not any(_league_id(candidate) == league_id for candidate in candidates if candidate is not None):
        raise ValueError(f"{label} snapshot league identity does not match configured Yahoo league")


def _players(team: dict[str, Any], label: str) -> list[dict[str, Any]]:
    players = team.get("players")
    if not isinstance(players, list) or not players:
        raise ValueError(f"{label} roster is empty or incomplete")
    seen: set[str] = set()
    normalized = []
    for player in players:
        if not isinstance(player, dict):
            raise ValueError(f"{label} roster contains an invalid player record")
        pid = str(player.get("playerId", player.get("id", ""))).strip()
        name = str(player.get("name", "")).strip()
        position = str(player.get("position", "")).strip().upper()
        if not pid or not name or not position:
            raise ValueError(f"{label} roster contains a player missing ID, name, or position")
        if pid in seen:
            raise ValueError(f"{label} roster contains duplicate player IDs")
        seen.add(pid)
        normalized.append({
            "provider_player_id": pid,
            "name": name,
            "position": position,
            "nfl_team": player.get("proTeam", player.get("team")),
            "lineup_slot": player.get("slot", player.get("selectedPosition")),
            "injury_status": player.get("injuryStatus"),
        })
    return normalized


def build_flaim_yahoo_live_snapshot(
    *,
    league_id: str,
    season: int,
    retrieved_at: str,
    league_info: dict[str, Any],
    own_roster: dict[str, Any],
    all_teams: dict[str, Any],
    available_players: dict[str, Any],
    standings: dict[str, Any],
) -> dict[str, Any]:
    """Build a validated, league-isolated snapshot bundle from five Flaim reads.

    Output is suitable for an explicit import-unverified bridge. It never upgrades
    source authority or marks provider-native roster eligibility as authenticated.
    """
    target = TARGETS.get(str(league_id))
    if target is None:
        raise ValueError("Yahoo league is not in the configured two-league allowlist")
    if isinstance(season, bool) or not isinstance(season, int) or not 2000 <= season <= 2100:
        raise ValueError("season is invalid")
    timestamp = datetime.fromisoformat(retrieved_at.replace("Z", "+00:00"))
    if timestamp.tzinfo is None or timestamp.utcoffset() is None:
        raise ValueError("retrieved_at must include a timezone")

    info = _data(league_info, "league settings")
    mine = _data(own_roster, "owned team roster")
    all_data = _data(all_teams, "all-team roster")
    available = _data(available_players, "available-player")
    ranks = _data(standings, "standings")
    for data, label in (
        (info, "league settings"), (mine, "owned team roster"),
        (all_data, "all-team roster"), (available, "available-player"),
        (ranks, "standings"),
    ):
        _assert_league_identity(data, str(league_id), label)

    if all_data.get("complete") is not True:
        raise ValueError("all-team roster snapshot is incomplete")
    teams = all_data.get("teams")
    expected_count = info.get("numTeams", info.get("num_teams", 12))
    if isinstance(expected_count, str) and expected_count.isdigit():
        expected_count = int(expected_count)
    if not isinstance(teams, list) or len(teams) != expected_count:
        raise ValueError("all-team roster count does not match league settings")
    seen_team_ids: set[str] = set()
    team_rows = []
    owned_team = None
    league_player_owners: dict[str, str] = {}
    for team in teams:
        if not isinstance(team, dict):
            raise ValueError("all-team roster contains an invalid team record")
        team_id = _id(team.get("teamId", team.get("team_id")))
        if not team_id or team_id in seen_team_ids:
            raise ValueError("all-team roster contains missing or duplicate team identities")
        seen_team_ids.add(team_id)
        roster_players = _players(team, f"team {team_id}")
        for player in roster_players:
            if player["provider_player_id"] in league_player_owners:
                raise ValueError("a player appears on multiple team rosters")
            league_player_owners[player["provider_player_id"]] = team_id
        row = {
            "team_id": team_id,
            "team_name": str(team.get("teamName", team.get("name", ""))),
            "owner_name": team.get("ownerName"),
            "players": roster_players,
        }
        team_rows.append(row)
        if team_id == target["team_id"]:
            owned_team = row

    if len(seen_team_ids) != expected_count or owned_team is None:
        raise ValueError("configured user team is missing from the complete league roster")
    own_team_id = _id(mine.get("teamId", mine.get("team_id", mine.get("teamKey", mine.get("team_key")))))
    if own_team_id != target["team_id"]:
        raise ValueError("owned-team roster does not match configured Yahoo team ID")
    own_players = _players(mine, "owned team")
    if {p["provider_player_id"] for p in own_players} != {
        p["provider_player_id"] for p in owned_team["players"]
    }:
        raise ValueError("owned-team roster conflicts with the all-team roster snapshot")

    raw_available = available.get("freeAgents", available.get("availablePlayers", []))
    if not isinstance(raw_available, list):
        raise ValueError("available-player list is malformed")
    available_rows = []
    available_ids: set[str] = set()
    for player in raw_available:
        pid = str(player.get("id", player.get("playerId", ""))).strip()
        name = str(player.get("name", "")).strip()
        if not pid or not name:
            raise ValueError("available-player record is missing provider ID or name")
        if pid in available_ids:
            raise ValueError("available-player list contains duplicate IDs")
        if pid in league_player_owners:
            raise ValueError("provider lists a rostered player as available")
        available_ids.add(pid)
        state = player.get("acquisitionState")
        if state not in {"free_agent", "waivers", None}:
            raise ValueError("available-player acquisition state is unsupported")
        available_rows.append({
            "provider_player_id": pid,
            "name": name,
            "position": player.get("position"),
            "nfl_team": player.get("team"),
            "acquisition_state": state,
            "waiver_date": player.get("waiverDate"),
            "injury_status": player.get("status", player.get("injuryStatus")),
            "market_owned_pct": player.get("percentOwned"),
            "season_stats": player.get("stats"),
            "fantasy_points": player.get("fantasyPoints"),
        })

    return {
        "provider": "yahoo",
        "bridge_source": "flaim_connected_yahoo",
        "source_authority": "connected_provider_read_unverified_by_dna",
        "verification_state": "imported_unverified",
        "read_only": True,
        "league_id": str(league_id),
        "league_key": target["league_key"],
        "league_name": str(info.get("name", target["league_key"])),
        "season": season,
        "team_id": target["team_id"],
        "team_name": target["team_name"],
        "retrieved_at": timestamp.isoformat(),
        "settings": info,
        "owned_roster": own_players,
        "all_teams_complete": True,
        "teams": team_rows,
        "available_players": available_rows,
        "standings": ranks.get("standings", []),
        "limitations": [
            "Flaim supplied the data; this is not a D.N.A.-authenticated Yahoo OAuth fetch.",
            "Imported roster membership and eligibility must not satisfy authenticated lineup gates.",
            "Available-player and injury information is a timestamped snapshot and may change.",
        ],
    }
