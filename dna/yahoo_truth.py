"""Normalized, privacy-conscious parsing of Yahoo league truth XML.

Only parsed fields are returned. Raw XML is neither retained nor logged.
"""
from __future__ import annotations

from collections.abc import Mapping, Iterable
from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256
from xml.etree import ElementTree

from .yahoo_schedule import YahooScheduleResult


class YahooTruthParseError(ValueError):
    """Raised when Yahoo league truth cannot be normalized completely."""


@dataclass(frozen=True)
class YahooRosterPlayer:
    player_key: str
    full_name: str
    primary_position: str
    eligible_positions: tuple[str, ...]
    selected_position: str | None
    status: str | None
    nfl_team: str | None = None


@dataclass(frozen=True)
class YahooTeamRoster:
    team_key: str
    players: tuple[YahooRosterPlayer, ...]
    retrieved_at: datetime
    payload_sha256: str


@dataclass(frozen=True)
class YahooStanding:
    team_key: str
    team_name: str | None
    rank: str | None
    playoff_seed: str | None
    wins: str | None
    losses: str | None
    ties: str | None
    points_for: str | None
    points_against: str | None


@dataclass(frozen=True)
class YahooStatCategory:
    stat_id: str
    name: str
    display_name: str
    sort_order: int | None
    position_types: tuple[str, ...]


@dataclass(frozen=True)
class YahooScoringRule:
    stat_id: str
    name: str
    display_name: str
    value: str
    position_types: tuple[str, ...]


@dataclass(frozen=True)
class YahooLeagueTruth:
    league_key: str
    week: int
    team_keys: tuple[str, ...]
    settings_verified: bool
    scoring_type: str
    num_teams: int
    roster_positions: tuple[tuple[str, int], ...]
    scoring_modifiers: tuple[tuple[str, str], ...]
    stat_categories: tuple[YahooStatCategory, ...]
    standings: tuple[YahooStanding, ...]
    rosters: tuple[YahooTeamRoster, ...]
    retrieved_at: datetime
    payload_hashes: tuple[tuple[str, str], ...]

    def as_readiness_snapshot(self, schedule: YahooScheduleResult):
        """Convert normalized provider truth into the fail-closed readiness contract."""
        from .shadow_readiness import LeagueTruthSnapshot

        return LeagueTruthSnapshot(
            league_key=self.league_key,
            team_keys=self.team_keys,
            settings_verified=self.settings_verified,
            roster_team_keys=self.roster_team_keys,
            standings_team_keys=self.standings_team_keys,
            available_players_retrieved=False,
            schedule=schedule,
            retrieved_at=self.retrieved_at,
            source="yahoo",
        )

    @property
    def scoring_rules(self) -> tuple[YahooScoringRule, ...]:
        categories = {item.stat_id: item for item in self.stat_categories}
        return tuple(
            YahooScoringRule(
                stat_id=stat_id, name=categories[stat_id].name,
                display_name=categories[stat_id].display_name,
                value=value, position_types=categories[stat_id].position_types,
            )
            for stat_id, value in self.scoring_modifiers
        )

    @property
    def roster_team_keys(self) -> tuple[str, ...]:
        return tuple(item.team_key for item in self.rosters)

    @property
    def standings_team_keys(self) -> tuple[str, ...]:
        return tuple(item.team_key for item in self.standings)


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _children(node: ElementTree.Element, name: str) -> list[ElementTree.Element]:
    return [child for child in list(node) if _local(child.tag) == name]


def _first(node: ElementTree.Element, name: str) -> ElementTree.Element | None:
    for child in node.iter():
        if _local(child.tag) == name:
            return child
    return None


def _text(node: ElementTree.Element, name: str) -> str | None:
    item = _first(node, name)
    if item is None or item.text is None:
        return None
    value = item.text.strip()
    return value or None


def _required(node: ElementTree.Element, name: str, context: str) -> str:
    value = _text(node, name)
    if value is None:
        raise YahooTruthParseError(f"{context} is missing {name}")
    return value


def _parse_root(payload: str, resource: str, league_key: str) -> ElementTree.Element:
    try:
        root = ElementTree.fromstring(payload)
    except (ElementTree.ParseError, TypeError) as exc:
        raise YahooTruthParseError(f"{resource} returned malformed XML") from exc
    if _local(root.tag) != "fantasy_content":
        raise YahooTruthParseError(f"{resource} returned unexpected XML root")
    returned_league = _text(root, "league_key")
    if resource.startswith("league/") and returned_league is None:
        raise YahooTruthParseError(f"{resource} is missing league_key")
    if returned_league is not None and returned_league != league_key:
        raise YahooTruthParseError(f"{resource} belongs to another league")
    return root


def _team_nodes(root: ElementTree.Element, resource: str) -> list[ElementTree.Element]:
    containers = [node for node in root.iter() if _local(node.tag) == "teams"]
    if not containers:
        raise YahooTruthParseError(f"{resource} is missing teams container")
    nodes = [child for child in list(containers[0]) if _local(child.tag) == "team"]
    if not nodes:
        raise YahooTruthParseError(f"{resource} contains no teams")
    return nodes


def _parse_roster_player(node: ElementTree.Element, context: str) -> YahooRosterPlayer:
    player_key = _required(node, "player_key", context)
    name_node = _first(node, "name")
    full_name = _text(name_node, "full") if name_node is not None else None
    if full_name is None:
        full_name = _text(node, "full")
    if full_name is None:
        raise YahooTruthParseError(f"{context} is missing player full name")
    primary = _text(node, "primary_position") or _text(node, "display_position")
    if primary is None:
        raise YahooTruthParseError(f"{context} is missing primary position")
    eligible_container = _first(node, "eligible_positions")
    eligible = ()
    if eligible_container is not None:
        eligible = tuple(
            child.text.strip()
            for child in list(eligible_container)
            if _local(child.tag) == "position" and child.text and child.text.strip()
        )
    selected_container = _first(node, "selected_position")
    selected = _text(selected_container, "position") if selected_container is not None else None
    if not eligible:
        raise YahooTruthParseError(f"{context} is missing eligible positions")
    if selected is None:
        raise YahooTruthParseError(f"{context} is missing selected roster position")
    status = _text(node, "status")
    return YahooRosterPlayer(
        player_key=player_key, full_name=full_name, primary_position=primary,
        eligible_positions=eligible, selected_position=selected, status=status,
        nfl_team=_text(node, "editorial_team_abbr") or _text(node, "team_abbr"),
    )


def parse_yahoo_league_truth(
    *,
    league_key: str,
    expected_team_keys: Iterable[str],
    week: int,
    payloads: Mapping[str, str],
    retrieved_at: Mapping[str, datetime],
) -> YahooLeagueTruth:
    """Parse settings, teams, standings, and all rosters for one league only."""
    raw_expected = tuple(str(key) for key in expected_team_keys)
    expected = tuple(dict.fromkeys(raw_expected))
    if not league_key or not expected:
        raise ValueError("league_key and expected_team_keys are required")
    if week < 1 or week > 30:
        raise ValueError("week is outside supported range")
    if len(expected) != len(raw_expected):
        raise ValueError("expected team keys must be unique")
    if any(not key.startswith(league_key + ".t.") for key in expected):
        raise ValueError("every expected team key must belong to requested league")
    required_resources = {
        f"league/{league_key}/settings",
        f"league/{league_key}/teams",
        f"league/{league_key}/standings",
        f"game/{league_key.split('.', 1)[0]}/stat_categories",
        *(f"team/{key}/roster;week={week}" for key in expected),
    }
    missing = required_resources - set(payloads)
    if missing:
        raise YahooTruthParseError("missing Yahoo resources: " + ", ".join(sorted(missing)))
    if required_resources - set(retrieved_at):
        raise YahooTruthParseError("missing Yahoo resource retrieval timestamps")

    parsed_roots = {
        resource: _parse_root(payloads[resource], resource, league_key)
        for resource in required_resources
    }
    for resource in required_resources:
        stamp = retrieved_at[resource]
        if stamp.tzinfo is None or stamp.utcoffset() is None:
            raise ValueError("all Yahoo resource timestamps must be timezone-aware")

    settings_resource = f"league/{league_key}/settings"
    settings_root = parsed_roots[settings_resource]
    settings = _first(settings_root, "settings")
    if settings is None:
        raise YahooTruthParseError("league settings resource has no settings node")
    scoring_type = _text(settings, "scoring_type")
    if scoring_type is None:
        raise YahooTruthParseError("league scoring_type is missing")
    raw_num_teams = _text(settings_root, "num_teams") or _text(settings, "num_teams")
    try:
        num_teams = int(raw_num_teams or "")
    except ValueError as exc:
        raise YahooTruthParseError("league num_teams is missing or invalid") from exc
    if num_teams != len(expected):
        raise YahooTruthParseError("league num_teams does not match expected team count")
    positions_container = _first(settings, "roster_positions")
    if positions_container is None:
        raise YahooTruthParseError("league roster_positions are missing")
    roster_positions: list[tuple[str, int]] = []
    for item in list(positions_container):
        if _local(item.tag) != "roster_position":
            continue
        position = _text(item, "position")
        count = _text(item, "count")
        if position is None or count is None:
            raise YahooTruthParseError("league roster position entry is incomplete")
        try:
            count_value = int(count)
        except ValueError as exc:
            raise YahooTruthParseError("league roster position count is invalid") from exc
        if count_value < 0:
            raise YahooTruthParseError("league roster position count cannot be negative")
        roster_positions.append((position, count_value))
    if not roster_positions:
        raise YahooTruthParseError("league roster positions are empty")
    scoring_modifiers: list[tuple[str, str]] = []
    modifiers_container = _first(settings, "stat_modifiers")
    if modifiers_container is None:
        raise YahooTruthParseError("league stat_modifiers are missing")
    seen_modifier_ids: set[str] = set()
    for node in modifiers_container.iter():
        if _local(node.tag) == "stat":
            stat_id = _text(node, "stat_id")
            value = _text(node, "value")
            if stat_id is not None and value is not None:
                if stat_id in seen_modifier_ids:
                    raise YahooTruthParseError(f"duplicate Yahoo scoring modifier {stat_id}")
                scoring_modifiers.append((stat_id, value))
                seen_modifier_ids.add(stat_id)
    if not scoring_modifiers:
        raise YahooTruthParseError("league scoring modifiers are missing")

    stat_categories_resource = f"game/{league_key.split('.', 1)[0]}/stat_categories"
    stat_categories_root = parsed_roots[stat_categories_resource]
    if _text(stat_categories_root, "game_key") not in {
        league_key.split(".", 1)[0], "nfl"
    }:
        raise YahooTruthParseError("Yahoo stat categories belong to another game")
    categories_container = _first(stat_categories_root, "stat_categories")
    if categories_container is None:
        raise YahooTruthParseError("Yahoo game stat_categories are missing")
    stat_categories: list[YahooStatCategory] = []
    seen_stat_ids: set[str] = set()
    for node in categories_container.iter():
        if _local(node.tag) != "stat":
            continue
        stat_id = _text(node, "stat_id")
        name = _text(node, "name")
        if stat_id is None or name is None:
            continue
        if stat_id in seen_stat_ids:
            raise YahooTruthParseError(f"duplicate Yahoo stat category {stat_id}")
        sort_order_text = _text(node, "sort_order")
        try:
            sort_order = int(sort_order_text) if sort_order_text is not None else None
        except ValueError:
            sort_order = None
        position_types = tuple(dict.fromkeys(
            child.text.strip()
            for child in node.iter()
            if _local(child.tag) == "position_type" and child.text and child.text.strip()
        ))
        stat_categories.append(YahooStatCategory(
            stat_id=stat_id, name=name,
            display_name=_text(node, "display_name") or name,
            sort_order=sort_order, position_types=position_types,
        ))
        seen_stat_ids.add(stat_id)
    if not stat_categories:
        raise YahooTruthParseError("Yahoo stat category mapping is empty")
    unknown_stat_ids = sorted(
        set(stat_id for stat_id, _ in scoring_modifiers) - seen_stat_ids
    )
    if unknown_stat_ids:
        raise YahooTruthParseError(
            "Yahoo scoring modifiers contain unknown stat IDs: " + ", ".join(unknown_stat_ids)
        )

    teams_resource = f"league/{league_key}/teams"
    team_nodes = _team_nodes(parsed_roots[teams_resource], teams_resource)
    team_keys = tuple(_required(node, "team_key", teams_resource) for node in team_nodes)
    if len(set(team_keys)) != len(team_keys) or set(team_keys) != set(expected):
        raise YahooTruthParseError("Yahoo team list does not exactly match expected teams")

    standings_resource = f"league/{league_key}/standings"
    standing_nodes = _team_nodes(parsed_roots[standings_resource], standings_resource)
    standings: list[YahooStanding] = []
    for node in standing_nodes:
        team_key = _required(node, "team_key", standings_resource)
        team_standings = _first(node, "team_standings")
        if team_standings is None:
            raise YahooTruthParseError(f"standings row missing team_standings for {team_key}")
        standings.append(YahooStanding(
            team_key=team_key,
            team_name=_text(node, "name"),
            rank=_text(team_standings, "rank"),
            playoff_seed=_text(team_standings, "playoff_seed"),
            wins=_text(team_standings, "wins"),
            losses=_text(team_standings, "losses"),
            ties=_text(team_standings, "ties"),
            points_for=_text(team_standings, "points_for"),
            points_against=_text(team_standings, "points_against"),
        ))
    standing_keys = tuple(item.team_key for item in standings)
    if len(set(standing_keys)) != len(standing_keys) or set(standing_keys) != set(expected):
        raise YahooTruthParseError("Yahoo standings do not exactly match expected teams")

    rosters: list[YahooTeamRoster] = []
    for team_key in expected:
        resource = f"team/{team_key}/roster;week={week}"
        root = parsed_roots[resource]
        returned_team = _text(root, "team_key")
        if returned_team is None or returned_team != team_key:
            raise YahooTruthParseError(f"roster response does not identify exact team {team_key}")
        players_container = _first(root, "players")
        if players_container is None:
            raise YahooTruthParseError(f"roster response missing players for {team_key}")
        players = tuple(
            _parse_roster_player(node, f"{team_key} roster player")
            for node in list(players_container)
            if _local(node.tag) == "player"
        )
        player_keys = tuple(player.player_key for player in players)
        if not players or len(set(player_keys)) != len(player_keys):
            raise YahooTruthParseError(f"roster is empty or has duplicate players for {team_key}")
        rosters.append(YahooTeamRoster(
            team_key=team_key, players=players,
            retrieved_at=retrieved_at[resource].astimezone(timezone.utc),
            payload_sha256=sha256(payloads[resource].encode("utf-8")).hexdigest(),
        ))

    oldest = min(stamp.astimezone(timezone.utc) for stamp in retrieved_at.values())
    hashes = tuple(sorted(
        (resource, sha256(payload.encode("utf-8")).hexdigest())
        for resource, payload in payloads.items()
    ))
    return YahooLeagueTruth(
        league_key=league_key, week=week, team_keys=team_keys,
        settings_verified=True, scoring_type=scoring_type, num_teams=num_teams,
        roster_positions=tuple(roster_positions),
        scoring_modifiers=tuple(scoring_modifiers),
        stat_categories=tuple(stat_categories),
        standings=tuple(standings), rosters=tuple(rosters),
        retrieved_at=oldest, payload_hashes=hashes,
    )
