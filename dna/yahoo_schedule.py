"""Yahoo team-level schedule fallback parser (no credentials or network policy)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Mapping
from xml.etree import ElementTree


class YahooScheduleParseError(ValueError):
    """Raised when Yahoo schedule XML is malformed or incomplete."""


@dataclass(frozen=True)
class YahooMatchup:
    week: int
    matchup_id: str
    home_team_key: str
    away_team_key: str


@dataclass(frozen=True)
class YahooScheduleResult:
    matchups: tuple[YahooMatchup, ...]
    requested_team_keys: tuple[str, ...]
    teams_with_response: tuple[str, ...]
    missing_team_responses: tuple[str, ...]
    unmatched_team_keys: tuple[str, ...]
    conflicts: tuple[str, ...]

    @property
    def complete(self) -> bool:
        return not (self.missing_team_responses or self.unmatched_team_keys or self.conflicts)


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _child_text(node: ElementTree.Element, name: str) -> str | None:
    for child in node.iter():
        if _local(child.tag) == name and child.text:
            return child.text.strip()
    return None


def parse_yahoo_team_matchups(
    xml_documents: Mapping[str, str],
    expected_team_keys: Iterable[str],
    weeks: Iterable[int] | None = None,
) -> YahooScheduleResult:
    """Combine authenticated per-team Yahoo matchups XML responses.

    The caller owns OAuth and HTTP transport. Each mapping key is the team key
    requested from Yahoo; each value is the raw XML response. Missing team
    responses, unpaired teams, and inconsistent duplicate records fail closed.
    """
    expected = tuple(dict.fromkeys(str(x) for x in expected_team_keys))
    requested_weeks = None if weeks is None else {int(x) for x in weeks}
    parsed: dict[tuple[int, str], YahooMatchup] = {}
    teams_with_response: list[str] = []
    conflicts: list[str] = []

    for requested_key, payload in xml_documents.items():
        requested_key = str(requested_key)
        try:
            root = ElementTree.fromstring(payload)
        except (ElementTree.ParseError, TypeError) as exc:
            raise YahooScheduleParseError(f"Invalid XML for team {requested_key}") from exc

        response_team_key = _child_text(root, "team_key")
        if response_team_key and response_team_key != requested_key:
            conflicts.append(f"response team mismatch: {requested_key} != {response_team_key}")
            continue
        teams_with_response.append(requested_key)

        for matchup_node in (n for n in root.iter() if _local(n.tag) == "matchup"):
            week_text = _child_text(matchup_node, "week")
            matchup_id = _child_text(matchup_node, "matchup_id")
            team_keys = [
                (n.text or "").strip()
                for n in matchup_node.iter()
                if _local(n.tag) == "team_key" and (n.text or "").strip()
            ]
            if not week_text or not matchup_id or len(team_keys) != 2:
                conflicts.append(f"malformed matchup in response for {requested_key}")
                continue
            try:
                week = int(week_text)
            except ValueError:
                conflicts.append(f"invalid week in response for {requested_key}")
                continue
            if requested_weeks is not None and week not in requested_weeks:
                continue
            if requested_key not in team_keys:
                conflicts.append(f"requested team absent from matchup {matchup_id}")
                continue
            if team_keys[0] == team_keys[1]:
                conflicts.append(f"self-pairing in matchup {matchup_id}")
                continue

            row = YahooMatchup(week, matchup_id, team_keys[0], team_keys[1])
            key = (week, matchup_id)
            prior = parsed.get(key)
            if prior is not None:
                prior_teams = {prior.home_team_key, prior.away_team_key}
                row_teams = {row.home_team_key, row.away_team_key}
                if prior_teams != row_teams:
                    conflicts.append(f"conflicting matchup {matchup_id} in week {week}")
            else:
                parsed[key] = row

    missing = tuple(team for team in expected if team not in teams_with_response)
    scheduled = {team for row in parsed.values() for team in (row.home_team_key, row.away_team_key)}
    unmatched = tuple(team for team in expected if team not in scheduled)
    return YahooScheduleResult(
        matchups=tuple(sorted(parsed.values(), key=lambda x: (x.week, x.matchup_id))),
        requested_team_keys=expected,
        teams_with_response=tuple(teams_with_response),
        missing_team_responses=missing,
        unmatched_team_keys=unmatched,
        conflicts=tuple(conflicts),
    )
