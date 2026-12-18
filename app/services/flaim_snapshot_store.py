"""Tenant-scoped storage for validated, read-only Flaim Yahoo snapshots."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import FlaimYahooLeagueSnapshotRow, new_id
from dna.yahoo_live_snapshot_bridge import TARGETS


def _timestamp(value: Any) -> datetime:
    if not isinstance(value, str):
        raise ValueError("snapshot retrieval timestamp is required")
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("snapshot retrieval timestamp must include a timezone")
    return parsed


def validate_flaim_snapshot(snapshot: dict[str, Any], path_league_id: str) -> tuple[str, str, int, datetime, str]:
    """Revalidate normalized content at the API boundary; never trust caller metadata."""
    if not isinstance(snapshot, dict):
        raise ValueError("snapshot must be an object")
    target = TARGETS.get(str(path_league_id))
    if target is None:
        raise ValueError("Yahoo league is not in the configured two-league allowlist")
    if snapshot.get("provider") != "yahoo":
        raise ValueError("snapshot provider must be Yahoo")
    if snapshot.get("bridge_source") != "flaim_connected_yahoo":
        raise ValueError("snapshot bridge source is not authorized")
    if snapshot.get("source_authority") != "connected_provider_read_unverified_by_dna":
        raise ValueError("snapshot source authority is not supported")
    if snapshot.get("verification_state") != "imported_unverified":
        raise ValueError("Flaim snapshots must remain imported_unverified")
    if snapshot.get("read_only") is not True:
        raise ValueError("Flaim snapshot must be read-only")
    if str(snapshot.get("league_id")) != str(path_league_id):
        raise ValueError("path league ID does not match snapshot league ID")
    if snapshot.get("league_key") != target["league_key"]:
        raise ValueError("snapshot league key does not match configured league")
    if snapshot.get("league_name") != target["league_name"]:
        raise ValueError("snapshot league name does not match configured league")
    team_id = str(snapshot.get("team_id", ""))
    if team_id != target["team_id"] or snapshot.get("team_name") != target["team_name"]:
        raise ValueError("snapshot owned-team identity does not match configured Yahoo team")
    season = snapshot.get("season")
    if isinstance(season, bool) or not isinstance(season, int) or season != 2026:
        raise ValueError("snapshot season does not match configured 2026 season")
    retrieved_at = _timestamp(snapshot.get("retrieved_at"))

    if snapshot.get("all_teams_complete") is not True:
        raise ValueError("all-team roster snapshot is incomplete")
    settings = snapshot.get("settings")
    teams = snapshot.get("teams")
    standings = snapshot.get("standings")
    owned_roster = snapshot.get("owned_roster")
    available = snapshot.get("available_players")
    if not isinstance(settings, dict) or not isinstance(teams, list) or len(teams) != 12:
        raise ValueError("snapshot must include settings and all 12 team rosters")
    configured_team_count = settings.get("numTeams", settings.get("num_teams", 12))
    if str(configured_team_count) != "12":
        raise ValueError("snapshot league settings do not confirm a 12-team league")
    if not isinstance(standings, list) or not isinstance(owned_roster, list) or not isinstance(available, list):
        raise ValueError("snapshot standings, owned roster, or available players are malformed")

    team_ids: set[str] = set()
    rostered_player_ids: set[str] = set()
    owned_team_players: set[str] | None = None
    for team in teams:
        if not isinstance(team, dict):
            raise ValueError("snapshot contains an invalid team record")
        current_team_id = str(team.get("team_id", "")).strip()
        players = team.get("players")
        if not current_team_id or current_team_id in team_ids or not isinstance(players, list) or not players:
            raise ValueError("snapshot contains a missing, duplicate, or empty team roster")
        team_ids.add(current_team_id)
        current_players: set[str] = set()
        for player in players:
            if not isinstance(player, dict):
                raise ValueError("snapshot contains an invalid roster player")
            player_id = str(player.get("provider_player_id", "")).strip()
            if not player_id or not player.get("name") or not player.get("position"):
                raise ValueError("snapshot roster player is missing identity fields")
            if player_id in rostered_player_ids:
                raise ValueError("player identity appears on multiple team rosters")
            rostered_player_ids.add(player_id)
            current_players.add(player_id)
        if current_team_id == team_id:
            owned_team_players = current_players
    if len(team_ids) != 12 or owned_team_players is None:
        raise ValueError("configured owned team is missing from complete rosters")

    if any(not isinstance(player, dict) for player in owned_roster):
        raise ValueError("owned roster contains an invalid player record")
    own_ids = {
        str(player.get("provider_player_id", "")).strip()
        for player in owned_roster
    }
    if not own_ids or "" in own_ids or own_ids != owned_team_players:
        raise ValueError("owned roster does not match the all-team roster")
    available_ids: set[str] = set()
    for player in available:
        if not isinstance(player, dict):
            raise ValueError("available-player list contains an invalid record")
        player_id = str(player.get("provider_player_id", "")).strip()
        if not player_id or not player.get("name") or player_id in available_ids:
            raise ValueError("available-player identity is missing or duplicated")
        if player_id in rostered_player_ids:
            raise ValueError("rostered player is incorrectly listed as available")
        available_ids.add(player_id)

    try:
        canonical = json.dumps(snapshot, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise ValueError("snapshot must contain valid JSON values") from exc
    digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    return team_id, str(season), season, retrieved_at, digest


def store_flaim_yahoo_snapshot(
    session: Session,
    *,
    owner_id: str,
    path_league_id: str,
    snapshot: dict[str, Any],
) -> FlaimYahooLeagueSnapshotRow:
    team_id, _season_text, season, retrieved_at, digest = validate_flaim_snapshot(
        snapshot, path_league_id
    )
    row = FlaimYahooLeagueSnapshotRow(
        id=new_id(),
        owner_id=owner_id,
        provider="yahoo",
        provider_league_id=str(path_league_id),
        provider_team_id=team_id,
        season=season,
        bridge_source="flaim_connected_yahoo",
        source_authority="connected_provider_read_unverified_by_dna",
        verification_state="imported_unverified",
        retrieved_at=retrieved_at,
        snapshot_sha256=digest,
        snapshot=snapshot,
    )
    session.add(row)
    session.flush()
    return row


def latest_flaim_yahoo_snapshot(
    session: Session, *, owner_id: str, league_id: str, season: int
) -> FlaimYahooLeagueSnapshotRow | None:
    return session.scalar(
        select(FlaimYahooLeagueSnapshotRow)
        .where(
            FlaimYahooLeagueSnapshotRow.owner_id == owner_id,
            FlaimYahooLeagueSnapshotRow.provider == "yahoo",
            FlaimYahooLeagueSnapshotRow.provider_league_id == str(league_id),
            FlaimYahooLeagueSnapshotRow.season == season,
        )
        .order_by(FlaimYahooLeagueSnapshotRow.retrieved_at.desc(), FlaimYahooLeagueSnapshotRow.created_at.desc())
        .limit(1)
    )
