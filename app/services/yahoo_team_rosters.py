"""Team-aware Yahoo roster snapshot parsing and append-only persistence.

These helpers do not authenticate payloads. Callers must obtain data with the tenant's
OAuth token and bind the league/team keys to a verified LeagueProfileRow before saving.
"""

from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from app.db.models import YahooTeamRosterPlayerRow, YahooTeamRosterSnapshotRow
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
    if not 2 <= expected_team_count <= 32:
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
            )
        )
    session.flush()
    return snapshot
