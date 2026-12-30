"""Team-aware Yahoo roster snapshot parsing and append-only persistence.

These helpers do not authenticate payloads. Callers must obtain data with the tenant's
OAuth token and bind the league/team keys to a verified LeagueProfileRow before saving.
"""

from datetime import UTC, datetime, timedelta
from collections.abc import Callable
from typing import Any

from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from app.db.models import LeagueProfileRow, YahooTeamRosterPlayerRow, YahooTeamRosterSnapshotRow
from app.services.roster_eligibility import persist_authenticated_yahoo_roster
from app.services.yahoo_roster import YahooRosterPlayer


class YahooLeagueTeam(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    provider_team_id: str
    provider_team_key: str
    name: str | None = None


def _walk(value: Any):
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from _walk(child)
    elif isinstance(value, list):
        for child in value:
            yield from _walk(child)


def extract_yahoo_league_teams(
    payload: dict[str, Any],
    *,
    league_key: str,
    expected_team_count: int,
    authenticated_team_id: str,
) -> list[YahooLeagueTeam]:
    """Extract a complete team directory bound to one exact Yahoo league key.

    The provider team directory is accepted only when it contains exactly the league's
    configured team count, unique numeric team IDs, exact team keys, and the user's
    authenticated team exactly once. Partial or mixed-league responses fail closed.
    """
    if not isinstance(payload, dict):
        raise ValueError("Yahoo league teams payload must be an object")
    parts = league_key.strip().split(".")
    if (
        len(parts) != 3
        or parts[1] != "l"
        or not parts[2].isdigit()
        or (not parts[0].isdigit() and parts[0] != "nfl")
    ):
        raise ValueError("Yahoo league key is invalid")
    if isinstance(expected_team_count, bool) or not isinstance(expected_team_count, int):
        raise ValueError("verified league team count must be an integer")
    if not 2 <= expected_team_count <= 20:
        raise ValueError("verified league team count is outside supported bounds")
    own_id = str(authenticated_team_id).strip()
    if not own_id.isdigit():
        raise ValueError("authenticated Yahoo team ID must be numeric")

    teams: dict[str, YahooLeagueTeam] = {}
    for node in _walk(payload):
        raw_key = node.get("team_key")
        if not isinstance(raw_key, str):
            continue
        key = raw_key.strip()
        key_parts = key.split(".")
        if (
            len(key_parts) != 5
            or key_parts[:4] != [parts[0], "l", parts[2], "t"]
            or not key_parts[4].isdigit()
        ):
            raise ValueError("Yahoo team directory contains a mismatched team key")
        team_id = key_parts[4]
        if team_id in teams:
            raise ValueError("Yahoo team directory contains duplicate team identities")
        raw_name = node.get("name")
        teams[team_id] = YahooLeagueTeam(
            provider_team_id=team_id,
            provider_team_key=key,
            name=str(raw_name).strip() if raw_name is not None else None,
        )

    if len(teams) != expected_team_count:
        raise ValueError("Yahoo team directory is incomplete or conflicts with verified league size")
    if list(teams).count(own_id) != 1:
        raise ValueError("authenticated user's Yahoo team is missing from league team directory")
    return sorted(teams.values(), key=lambda team: int(team.provider_team_id))


def persist_yahoo_team_roster_snapshot(
    session: Session,
    *,
    owner_id: str,
    provider_user_id: str,
    provider_league_id: str,
    season: int,
    week: int = 1,
    team: YahooLeagueTeam,
    players: list[YahooRosterPlayer],
    source_record_id: str,
    retrieved_at: datetime,
) -> YahooTeamRosterSnapshotRow:
    """Append one parsed team roster; never overwrite a prior team snapshot."""
    if retrieved_at.tzinfo is None or retrieved_at.utcoffset() is None:
        raise ValueError("Yahoo roster retrieval timestamp must include a timezone")
    if not all(
        value.strip()
        for value in (owner_id, provider_user_id, provider_league_id, source_record_id)
    ):
        raise ValueError("tenant, league and provider source identities are required")
    if not 2000 <= season <= 2100:
        raise ValueError("Yahoo roster season is invalid")
    if isinstance(week, bool) or not isinstance(week, int) or not 1 <= week <= 18:
        raise ValueError("Yahoo NFL roster week must be an integer from 1 through 18")
    if not team.provider_team_id.isdigit():
        raise ValueError("Yahoo provider team ID must be numeric")
    key_parts = team.provider_team_key.split(".")
    if (
        len(key_parts) != 5
        or key_parts[1] != "l"
        or key_parts[2] != provider_league_id.strip()
        or key_parts[3] != "t"
        or key_parts[4] != team.provider_team_id
    ):
        raise ValueError("Yahoo team key does not match the persisted league and team IDs")
    if not players:
        raise ValueError("empty Yahoo team roster cannot be persisted")
    provider_ids = [player.provider_player_id for player in players]
    canonical_ids = [player.canonical_player_id for player in players]
    if len(provider_ids) != len(set(provider_ids)) or len(canonical_ids) != len(set(canonical_ids)):
        raise ValueError("Yahoo team roster contains duplicate player identities")

    snapshot = YahooTeamRosterSnapshotRow(
        owner_id=owner_id.strip(),
        provider="yahoo",
        provider_user_id=provider_user_id.strip(),
        provider_league_id=provider_league_id.strip(),
        season=season,
        week=week,
        provider_team_id=team.provider_team_id,
        provider_team_key=team.provider_team_key,
        source_provider="yahoo",
        source_record_id=source_record_id.strip(),
        retrieved_at=retrieved_at.astimezone(UTC),
        completeness_state="provider_response_parsed",
        player_count=len(players),
    )
    session.add(snapshot)
    session.flush()
    for player in players:
        session.add(
            YahooTeamRosterPlayerRow(
                snapshot_id=snapshot.id,
                provider_player_id=player.provider_player_id,
                canonical_player_id=player.canonical_player_id,
                position=player.position,
                eligible_positions=list(player.eligible_positions),
                eligibility_state=player.eligibility_state,
                selected_position=player.selected_position,
                lineup_slot_state=player.lineup_slot_state,
                lock_state=player.lock_state,
            )
        )
    session.flush()
    return snapshot



def extract_yahoo_roster_team_key(payload: dict[str, Any]) -> str:
    """Require one unambiguous team identity in the provider roster response."""
    if not isinstance(payload, dict):
        raise ValueError("Yahoo roster payload must be an object")
    keys = {
        node["team_key"].strip()
        for node in _walk(payload)
        if isinstance(node.get("team_key"), str) and node["team_key"].strip()
    }
    if len(keys) != 1:
        raise ValueError("Yahoo roster response must contain exactly one team identity")
    return next(iter(keys))


def ingest_yahoo_league_team_rosters(
    session: Session,
    *,
    owner_id: str,
    provider_user_id: str,
    provider_league_id: str,
    season: int,
    week: int = 1,
    league_key: str,
    expected_team_count: int,
    authenticated_team_id: str,
    fetch_team_directory: Callable[[], dict[str, Any]],
    fetch_team_roster: Callable[[YahooLeagueTeam], dict[str, Any]],
    parse_roster_players: Callable[[dict[str, Any]], list[YahooRosterPlayer]],
    retrieved_at: datetime,
) -> list[YahooTeamRosterSnapshotRow]:
    """Fetch, validate and parse every team before writing any roster snapshot.

    The callbacks must be bound by the caller to the authenticated tenant's Yahoo
    OAuth token and fixed Yahoo API client. The caller owns the surrounding database
    transaction and must commit only after this function returns successfully.
    """
    if retrieved_at.tzinfo is None or retrieved_at.utcoffset() is None:
        raise ValueError("Yahoo roster retrieval timestamp must include a timezone")
    if not owner_id.strip() or not provider_user_id.strip():
        raise ValueError("authenticated tenant and Yahoo user identities are required")
    if not 2000 <= season <= 2100:
        raise ValueError("Yahoo roster season is invalid")
    if isinstance(week, bool) or not isinstance(week, int) or not 1 <= week <= 18:
        raise ValueError("Yahoo NFL roster week must be an integer from 1 through 18")
    if not league_key.endswith(f".l.{provider_league_id.strip()}"):
        raise ValueError("Yahoo league key does not match the verified league ID")

    directory_payload = fetch_team_directory()
    teams = extract_yahoo_league_teams(
        directory_payload,
        league_key=league_key,
        expected_team_count=expected_team_count,
        authenticated_team_id=authenticated_team_id,
    )

    # Complete all provider reads and player parsing before the first INSERT.
    parsed_rosters: list[tuple[YahooLeagueTeam, list[YahooRosterPlayer]]] = []
    for team in teams:
        roster_payload = fetch_team_roster(team)
        returned_team_key = extract_yahoo_roster_team_key(roster_payload)
        if returned_team_key != team.provider_team_key:
            raise ValueError("Yahoo roster response team identity does not match requested team")
        players = parse_roster_players(roster_payload)
        if not players:
            raise ValueError("Yahoo team roster is empty or incomplete")
        parsed_rosters.append((team, players))

    timestamp = retrieved_at.astimezone(UTC)
    snapshots = []
    for team, players in parsed_rosters:
        source_record_id = (
            f"yahoo:{team.provider_team_key}:roster:{timestamp.isoformat()}"
        )
        snapshots.append(
            persist_yahoo_team_roster_snapshot(
                session,
                owner_id=owner_id,
                provider_user_id=provider_user_id,
                provider_league_id=provider_league_id,
                season=season,
                week=week,
                team=team,
                players=players,
                source_record_id=source_record_id,
                retrieved_at=timestamp,
            )
        )
    return snapshots



def ingest_authenticated_yahoo_team_rosters(
    session: Session,
    *,
    profile: LeagueProfileRow,
    authenticated_owner_id: str,
    authenticated_provider_user_id: str,
    league_key: str,
    expected_team_count: int,
    authenticated_team_id: str,
    fetch_team_directory: Callable[[], dict[str, Any]],
    fetch_team_roster: Callable[[YahooLeagueTeam], dict[str, Any]],
    parse_roster_players: Callable[[dict[str, Any]], list[YahooRosterPlayer]],
    retrieved_at: datetime,
    week: int,
    now: datetime | None = None,
) -> list[YahooTeamRosterSnapshotRow]:
    """Persist a complete OAuth-bound league roster set with verified eligibility.

    The fetch callbacks must be created inside the authenticated Yahoo OAuth service
    using the exact tenant-bound token. This method binds their results to the
    authenticated owner, Yahoo account, verified league profile and authenticated
    team, fetches every team's roster before writing, and persists append-only
    team snapshots. The user's own roster is also written to the authoritative
    LeagueRosterPlayerRow table used by lineup safety checks.
    """
    if not all(value.strip() for value in (
        authenticated_owner_id, authenticated_provider_user_id, league_key, authenticated_team_id
    )):
        raise ValueError("authenticated owner, Yahoo user, league and team identities are required")
    if (
        profile.owner_id != authenticated_owner_id
        or profile.provider.strip().lower() != "yahoo"
        or profile.provider_user_id != authenticated_provider_user_id
        or profile.provider_team_id != authenticated_team_id
        or profile.verification_state != "verified"
    ):
        raise PermissionError("Yahoo league profile does not match the authenticated tenant and team")
    dna_metadata = profile.configuration.get("_dna", {}) if isinstance(profile.configuration, dict) else {}
    if (
        dna_metadata.get("verification_source") != "authenticated_yahoo_oauth_import"
        or dna_metadata.get("provider_user_id") != authenticated_provider_user_id
        or dna_metadata.get("league_key") != league_key
        or dna_metadata.get("team_key") != f"{league_key}.t.{authenticated_team_id}"
    ):
        raise PermissionError("Yahoo league profile lacks matching authenticated OAuth provenance")
    league_parts = league_key.strip().split(".")
    if (
        len(league_parts) != 3
        or league_parts[1] != "l"
        or league_parts[2] != profile.provider_league_id
    ):
        raise ValueError("Yahoo league key does not match the verified league profile")
    if profile.season < 2000 or profile.season > 2100:
        raise ValueError("verified Yahoo league profile season is invalid")
    configured_team_count = profile.configuration.get("num_teams")
    if (
        isinstance(configured_team_count, bool)
        or not isinstance(configured_team_count, int)
        or configured_team_count != expected_team_count
    ):
        raise ValueError("team directory count does not match verified league settings")
    if retrieved_at.tzinfo is None or retrieved_at.utcoffset() is None:
        raise ValueError("authenticated roster retrieval timestamp must include a timezone")
    timestamp = retrieved_at.astimezone(UTC)
    checked_at = now or datetime.now(UTC)
    if checked_at.tzinfo is None or checked_at.utcoffset() is None:
        raise ValueError("now must include a timezone")
    checked_at = checked_at.astimezone(UTC)
    if timestamp > checked_at or checked_at - timestamp > timedelta(minutes=15):
        raise ValueError("authenticated Yahoo roster snapshot is future-dated or stale")
    profile_time = profile.retrieved_at
    if profile_time.tzinfo is None or profile_time.utcoffset() is None:
        profile_time = profile_time.replace(tzinfo=UTC)
    profile_age = timestamp - profile_time.astimezone(UTC)
    if profile_age < timedelta(0) or profile_age > timedelta(days=7):
        raise ValueError("authenticated Yahoo league profile is stale or future-dated")
    if isinstance(week, bool) or not isinstance(week, int) or not 1 <= week <= 18:
        raise ValueError("Yahoo NFL roster week must be between 1 and 18")

    directory = extract_yahoo_league_teams(
        fetch_team_directory(),
        league_key=league_key,
        expected_team_count=expected_team_count,
        authenticated_team_id=authenticated_team_id,
    )
    parsed: list[tuple[YahooLeagueTeam, list[YahooRosterPlayer]]] = []
    all_canonical_ids: set[str] = set()
    all_provider_ids: set[str] = set()
    for team in directory:
        response = fetch_team_roster(team)
        if extract_yahoo_roster_team_key(response) != team.provider_team_key:
            raise ValueError("Yahoo roster response team identity does not match requested team")
        players = parse_roster_players(response)
        if not players:
            raise ValueError(f"Yahoo team {team.provider_team_id} roster is incomplete")
        for player in players:
            if not player.eligible_positions:
                raise ValueError(f"Yahoo team {team.provider_team_id} has unverified eligibility for {player.canonical_player_id}")
            if player.canonical_player_id in all_canonical_ids:
                raise ValueError("a canonical NFL player appears on more than one Yahoo team roster")
            if player.provider_player_id in all_provider_ids:
                raise ValueError("a Yahoo provider player ID appears on more than one team roster")
            all_canonical_ids.add(player.canonical_player_id)
            all_provider_ids.add(player.provider_player_id)
        verified_players = [
            player.model_copy(update={"eligibility_state": "verified"})
            for player in players
        ]
        parsed.append((team, verified_players))

    own = next((players for team, players in parsed if team.provider_team_id == authenticated_team_id), None)
    if own is None:
        raise ValueError("authenticated Yahoo team is missing from the complete roster set")

    # All provider reads and identity checks have completed; now persist within the
    # caller-owned transaction. Any later failure must roll back the whole transaction.
    persist_authenticated_yahoo_roster(
        session,
        owner_id=authenticated_owner_id,
        profile=profile,
        players=own,
        retrieved_at=timestamp,
    )
    snapshots = []
    for team, players in parsed:
        source_record_id = f"yahoo:authenticated:{team.provider_team_key}:roster:{timestamp.isoformat()}"
        snapshot = YahooTeamRosterSnapshotRow(
            owner_id=authenticated_owner_id,
            provider="yahoo",
            provider_user_id=authenticated_provider_user_id,
            provider_league_id=profile.provider_league_id,
            season=profile.season,
            week=week,
            provider_team_id=team.provider_team_id,
            provider_team_key=team.provider_team_key,
            source_provider="yahoo",
            source_record_id=source_record_id,
            retrieved_at=timestamp,
            completeness_state="authenticated_verified",
            player_count=len(players),
        )
        session.add(snapshot)
        session.flush()
        for player in players:
            session.add(
                YahooTeamRosterPlayerRow(
                    snapshot_id=snapshot.id,
                    provider_player_id=player.provider_player_id,
                    canonical_player_id=player.canonical_player_id,
                    position=player.position,
                    eligible_positions=list(player.eligible_positions),
                    eligibility_state="verified",
                    selected_position=player.selected_position,
                    lineup_slot_state=player.lineup_slot_state,
                    lock_state=player.lock_state,
                )
            )
        snapshots.append(snapshot)
    session.flush()
    return snapshots
