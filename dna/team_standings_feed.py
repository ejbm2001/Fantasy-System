"""Read-only ESPN NFL standings adapter for team motivation/context intelligence."""
from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
import json
import re
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from .models import EvidenceRecord, EvidenceStatus

ESPN_STANDINGS_URL = "https://site.api.espn.com/apis/v2/sports/football/nfl/standings"
SOURCE_NAME = "espn-public-nfl-standings"


class StandingsFeedError(RuntimeError):
    """Raised when ESPN standings cannot be parsed or validated."""


def _https_get(url: str, timeout: float) -> str:
    request = Request(url, headers={
        "Accept": "application/json",
        "User-Agent": "DNA-Fantasy-Intelligence/0.1",
    })
    with urlopen(request, timeout=timeout) as response:
        if response.status != 200:
            raise StandingsFeedError(f"ESPN standings returned HTTP {response.status}")
        return response.read().decode("utf-8")


@dataclass(frozen=True)
class NFLTeamStanding:
    team_id: str
    team: str
    team_name: str
    conference: str | None
    division: str | None
    wins: int
    losses: int
    ties: int
    win_pct: float | None
    points_for: float | None
    points_against: float | None
    playoff_seed: int | None
    games_behind: float | None
    streak: str | None
    clinched: bool | None
    eliminated: bool | None
    retrieved_at: datetime
    evidence: EvidenceRecord


@dataclass(frozen=True)
class TeamStandingsResult:
    season: int
    teams: tuple[NFLTeamStanding, ...]
    retrieved_at: datetime
    expected_team_count: int
    rejected_rows: tuple[str, ...]

    @property
    def complete(self) -> bool:
        return (
            len(self.teams) == self.expected_team_count
            and len({item.team for item in self.teams}) == self.expected_team_count
            and not self.rejected_rows
        )


class ESPNStandingsAdapter:
    def __init__(
        self,
        *,
        transport: Callable[[str, float], str] = _https_get,
        clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
        timeout_seconds: float = 20.0,
        expected_team_count: int = 32,
    ) -> None:
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        self.transport, self.clock = transport, clock
        self.timeout_seconds = timeout_seconds
        self.expected_team_count = expected_team_count

    def fetch_standings(self, season: int) -> TeamStandingsResult:
        if not 2000 <= season <= 2100:
            raise ValueError("season is outside supported range")
        url = ESPN_STANDINGS_URL + "?" + urlencode({"season": season})
        try:
            document = json.loads(self.transport(url, self.timeout_seconds))
        except Exception as exc:
            raise StandingsFeedError("ESPN standings request or JSON parsing failed") from exc
        if not isinstance(document, Mapping):
            raise StandingsFeedError("ESPN standings root must be an object")
        now = self.clock()
        if now.tzinfo is None or now.utcoffset() is None:
            raise ValueError("standings clock must be timezone-aware")
        now = now.astimezone(timezone.utc)
        entries: list[tuple[Mapping, str | None]] = []
        self._collect_entries(document, None, entries)
        if not entries:
            raise StandingsFeedError("ESPN standings entries are missing")
        teams: list[NFLTeamStanding] = []
        rejected: list[str] = []
        seen: set[str] = set()
        for index, (entry, group_name) in enumerate(entries):
            try:
                team = entry.get("team")
                if not isinstance(team, Mapping):
                    raise ValueError("team object is missing")
                team_abbr = self._text(team.get("abbreviation"), "team.abbreviation").upper()
                team_id = self._text(team.get("id"), "team.id")
                team_name = self._text(
                    team.get("displayName") or team.get("name"), "team.displayName"
                )
                if team_abbr in seen:
                    rejected.append(f"entry[{index}]: duplicate team row for {team_abbr}")
                    continue
                stats = self._stats(entry)
                record = self._record_summary(entry)
                wins = self._int_stat(stats, ("wins",), record[0] if record else None)
                losses = self._int_stat(stats, ("losses",), record[1] if record else None)
                ties = self._int_stat(stats, ("ties",), record[2] if record else 0)
                if wins is None or losses is None:
                    raise ValueError("wins/losses are missing")
                win_pct = self._float_stat(stats, ("winPercent", "winPct"))
                if win_pct is None and wins + losses + ties:
                    win_pct = (wins + 0.5 * ties) / (wins + losses + ties)
                points_for = self._float_stat(stats, ("pointsFor", "pf"))
                points_against = self._float_stat(stats, ("pointsAgainst", "pa"))
                seed = self._int_stat(stats, ("playoffSeed", "seed"), None)
                games_behind = self._float_stat(stats, ("gamesBehind", "gb"))
                streak_value = self._value(stats, ("streak",))
                clinched = self._bool_stat(stats, ("clinched", "isClinched", "clincher"))
                eliminated = self._bool_stat(stats, ("eliminated", "isEliminated"))
                conference = None
                division = None
                if group_name:
                    parts = group_name.split()
                    if parts and parts[0].upper() in {"AFC", "NFC"}:
                        conference = parts[0].upper()
                        division = " ".join(parts[1:]) or None
                evidence = EvidenceRecord(
                    evidence_id=f"espn-standings-{season}-{team_abbr}",
                    status=EvidenceStatus.INFERRED,
                    source=SOURCE_NAME,
                    retrieved_at=now,
                    statement=(
                        f"ESPN standings snapshot for {team_abbr}: "
                        f"{wins}-{losses}-{ties}; playoff seed and clinch markers "
                        "are retained only when supplied by source."
                    ),
                    source_url=url,
                )
                teams.append(NFLTeamStanding(
                    team_id=team_id, team=team_abbr, team_name=team_name,
                    conference=conference, division=division,
                    wins=wins, losses=losses, ties=ties, win_pct=win_pct,
                    points_for=points_for, points_against=points_against,
                    playoff_seed=seed, games_behind=games_behind,
                    streak=str(streak_value) if streak_value is not None else None,
                    clinched=clinched, eliminated=eliminated,
                    retrieved_at=now, evidence=evidence,
                ))
                seen.add(team_abbr)
            except (TypeError, ValueError) as exc:
                rejected.append(f"entry[{index}]: {exc}")
        return TeamStandingsResult(
            season=season, teams=tuple(sorted(teams, key=lambda item: item.team)),
            retrieved_at=now, expected_team_count=self.expected_team_count,
            rejected_rows=tuple(rejected),
        )

    @classmethod
    def _collect_entries(
        cls, node: object, group_name: str | None,
        output: list[tuple[Mapping, str | None]],
    ) -> None:
        if isinstance(node, Mapping):
            name = node.get("name") if isinstance(node.get("name"), str) else group_name
            standings = node.get("standings")
            if isinstance(standings, Mapping) and isinstance(standings.get("entries"), list):
                for entry in standings["entries"]:
                    if isinstance(entry, Mapping):
                        output.append((entry, name))
            if isinstance(node.get("entries"), list):
                for entry in node["entries"]:
                    if isinstance(entry, Mapping):
                        output.append((entry, name))
            for key, value in node.items():
                if key not in {"entries", "standings"}:
                    cls._collect_entries(value, name, output)
        elif isinstance(node, list):
            for item in node:
                cls._collect_entries(item, group_name, output)

    @staticmethod
    def _stats(entry: Mapping) -> dict[str, object]:
        raw = entry.get("stats", [])
        result: dict[str, object] = {}
        if isinstance(raw, list):
            for item in raw:
                if not isinstance(item, Mapping):
                    continue
                name = item.get("name") or item.get("abbreviation") or item.get("shortDisplayName")
                if isinstance(name, str):
                    value = item.get("value")
                    if value is None:
                        value = item.get("displayValue")
                    result[name] = value
        elif isinstance(raw, Mapping):
            result.update(raw)
        return result

    @staticmethod
    def _value(stats: dict[str, object], names: tuple[str, ...]) -> object | None:
        for name in names:
            if name in stats and stats[name] is not None:
                return stats[name]
        return None

    @classmethod
    def _int_stat(
        cls, stats: dict[str, object], names: tuple[str, ...], fallback: int | None
    ) -> int | None:
        value = cls._value(stats, names)
        if value is None:
            return fallback
        try:
            return int(float(value))
        except (TypeError, ValueError):
            return fallback

    @classmethod
    def _float_stat(cls, stats: dict[str, object], names: tuple[str, ...]) -> float | None:
        value = cls._value(stats, names)
        if value is None:
            return None
        try:
            return float(value)
        except (TypeError, ValueError):
            return None

    @classmethod
    def _bool_stat(cls, stats: dict[str, object], names: tuple[str, ...]) -> bool | None:
        value = cls._value(stats, names)
        if value is None:
            return None
        if isinstance(value, bool):
            return value
        normalized = str(value).strip().casefold()
        if normalized in {"true", "1", "yes", "y", "x", "clinched"}:
            return True
        if normalized in {"false", "0", "no", "n", "not clinched", "not eliminated"}:
            return False
        return None

    @staticmethod
    def _record_summary(entry: Mapping) -> tuple[int, int, int] | None:
        summary = entry.get("summary") or entry.get("recordSummary")
        if not isinstance(summary, str):
            records = entry.get("records")
            if isinstance(records, Mapping):
                items = records.get("items")
                if isinstance(items, list) and items and isinstance(items[0], Mapping):
                    summary = items[0].get("summary")
        if not isinstance(summary, str):
            return None
        match = re.search(r"(\d+)-(\d+)(?:-(\d+))?", summary)
        if not match:
            return None
        return int(match.group(1)), int(match.group(2)), int(match.group(3) or 0)

    @staticmethod
    def _text(value: object, field: str) -> str:
        if not isinstance(value, (str, int)) or isinstance(value, bool):
            raise ValueError(f"{field} is required")
        result = str(value).strip()
        if not result:
            raise ValueError(f"{field} is empty")
        return result
