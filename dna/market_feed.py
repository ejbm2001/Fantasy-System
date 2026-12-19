"""Read-only ESPN NFL scoreboard market-line adapter.

The endpoint is public but undocumented. Current spread/total and bookmaker
prices are inferred market snapshots, not official league facts. Handle and
ticket percentages remain None unless the provider explicitly supplies them.
"""
from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
import json
import math
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from .models import EvidenceRecord, EvidenceStatus

ESPN_SCOREBOARD_URL = "https://site.api.espn.com/apis/site/v2/sports/football/nfl/scoreboard"
SOURCE_NAME = "espn-public-nfl-market-lines"


class MarketFeedError(RuntimeError):
    """Raised when ESPN market data cannot be normalized safely."""


def _https_get(url: str, timeout: float) -> str:
    request = Request(url, headers={
        "Accept": "application/json",
        "User-Agent": "DNA-Fantasy-Intelligence/0.1",
    })
    with urlopen(request, timeout=timeout) as response:
        if response.status != 200:
            raise MarketFeedError(f"ESPN scoreboard returned HTTP {response.status}")
        return response.read().decode("utf-8")


@dataclass(frozen=True)
class NFLMarketLine:
    event_id: str
    game_date: datetime
    home_team: str
    away_team: str
    provider: str
    details: str | None
    spread: float | None
    total: float | None
    home_moneyline: float | None
    away_moneyline: float | None
    over_odds: float | None
    under_odds: float | None
    handle_pct: float | None
    ticket_pct: float | None
    retrieved_at: datetime
    evidence: EvidenceRecord
    venue_name: str | None = None
    venue_city: str | None = None
    venue_state: str | None = None
    game_state: str | None = None


@dataclass(frozen=True)
class MarketFeedResult:
    season: int
    week: int
    events_seen: int
    lines: tuple[NFLMarketLine, ...]
    events_without_odds: tuple[str, ...]
    rejected: tuple[str, ...]
    retrieved_at: datetime

    @property
    def complete(self) -> bool:
        return bool(self.events_seen) and bool(self.lines) and not self.events_without_odds and not self.rejected


class ESPNMarketAdapter:
    def __init__(
        self,
        *,
        transport: Callable[[str, float], str] = _https_get,
        clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
        timeout_seconds: float = 15.0,
    ) -> None:
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        self.transport = transport
        self.clock = clock
        self.timeout_seconds = timeout_seconds

    def fetch_week(self, season: int, week: int, *, season_type: int = 2) -> MarketFeedResult:
        if season < 2000 or season > 2100 or week < 1 or week > 30:
            raise ValueError("season or week is outside valid range")
        if season_type not in {1, 2, 3}:
            raise ValueError("season_type must be preseason, regular season, or postseason")
        now = self.clock()
        if now.tzinfo is None or now.utcoffset() is None:
            raise ValueError("adapter clock must be timezone-aware")
        now = now.astimezone(timezone.utc)
        url = ESPN_SCOREBOARD_URL + "?" + urlencode({
            "dates": season, "seasontype": season_type, "week": week,
        })
        try:
            document = json.loads(self.transport(url, self.timeout_seconds))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise MarketFeedError("ESPN scoreboard request or JSON parsing failed") from exc
        if not isinstance(document, Mapping) or not isinstance(document.get("events"), list):
            raise MarketFeedError("ESPN scoreboard events array is missing")
        lines: list[NFLMarketLine] = []
        missing: list[str] = []
        rejected: list[str] = []
        seen: set[tuple[str, str]] = set()
        events = document["events"]
        for index, event in enumerate(events):
            try:
                if not isinstance(event, Mapping):
                    raise ValueError("event must be an object")
                event_id = self._text(event.get("id"), "event.id")
                raw_date = self._text(event.get("date"), "event.date")
                game_date = datetime.fromisoformat(raw_date.replace("Z", "+00:00"))
                if game_date.tzinfo is None or game_date.utcoffset() is None:
                    raise ValueError("event.date must include timezone")
                competitions = event.get("competitions")
                if not isinstance(competitions, list) or not competitions:
                    raise ValueError("event competitions are missing")
                competition = competitions[0]
                if not isinstance(competition, Mapping):
                    raise ValueError("competition must be an object")
                home, away = self._teams(competition.get("competitors"))
                venue = competition.get("venue")
                venue_name = (
                    venue.get("fullName") if isinstance(venue, Mapping)
                    and isinstance(venue.get("fullName"), str) else None
                )
                venue_address = venue.get("address") if isinstance(venue, Mapping) else None
                venue_city = (
                    venue_address.get("city") if isinstance(venue_address, Mapping)
                    and isinstance(venue_address.get("city"), str) else None
                )
                venue_state = (
                    venue_address.get("state") if isinstance(venue_address, Mapping)
                    and isinstance(venue_address.get("state"), str) else None
                )
                status = event.get("status")
                status_type = status.get("type") if isinstance(status, Mapping) else None
                game_state = (
                    status_type.get("state") if isinstance(status_type, Mapping)
                    and isinstance(status_type.get("state"), str) else None
                )
                odds = competition.get("odds")
                if isinstance(odds, Mapping):
                    odds_rows = [odds]
                elif isinstance(odds, list):
                    odds_rows = odds
                else:
                    odds_rows = []
                if not odds_rows:
                    missing.append(event_id)
                    continue
                line_count_before = len(lines)
                for odds_index, item in enumerate(odds_rows):
                    if not isinstance(item, Mapping):
                        rejected.append(f"event[{index}].odds[{odds_index}]: not an object")
                        continue
                    provider_obj = item.get("provider")
                    provider = (
                        self._text(provider_obj.get("name"), "provider.name")
                        if isinstance(provider_obj, Mapping) else "unknown"
                    )
                    spread = self._optional_number(item.get("spread"), "spread")
                    total = self._optional_number(item.get("overUnder"), "overUnder")
                    if spread is None or total is None:
                        continue
                    home_odds = item.get("homeTeamOdds")
                    away_odds = item.get("awayTeamOdds")
                    home_ml = self._optional_number(
                        home_odds.get("moneyLine") if isinstance(home_odds, Mapping) else None,
                        "home moneyLine",
                    )
                    away_ml = self._optional_number(
                        away_odds.get("moneyLine") if isinstance(away_odds, Mapping) else None,
                        "away moneyLine",
                    )
                    over_odds = self._optional_number(item.get("overOdds"), "overOdds")
                    under_odds = self._optional_number(item.get("underOdds"), "underOdds")
                    handle = self._optional_pct(
                        item.get("handlePercentage", item.get("handlePct")), "handle percentage"
                    )
                    tickets = self._optional_pct(
                        item.get("ticketPercentage", item.get("ticketPct")), "ticket percentage"
                    )
                    identity = (event_id, provider)
                    if identity in seen:
                        continue
                    evidence = EvidenceRecord(
                        evidence_id=f"espn-market-{event_id}-{len(lines)}",
                        status=EvidenceStatus.INFERRED,
                        source=SOURCE_NAME,
                        retrieved_at=now,
                        statement=(
                            f"ESPN market snapshot for {away} at {home}, provider {provider}; "
                            "current line only unless separately timestamped history is supplied."
                        ),
                        source_url=url,
                    )
                    lines.append(NFLMarketLine(
                        event_id=event_id, game_date=game_date.astimezone(timezone.utc),
                        home_team=home, away_team=away, provider=provider,
                        details=item.get("details") if isinstance(item.get("details"), str) else None,
                        spread=spread, total=total, home_moneyline=home_ml,
                        away_moneyline=away_ml, over_odds=over_odds, under_odds=under_odds,
                        handle_pct=handle, ticket_pct=tickets, retrieved_at=now,
                        evidence=evidence, venue_name=venue_name,
                        venue_city=venue_city, venue_state=venue_state,
                        game_state=game_state,
                    ))
                    seen.add(identity)
                if len(lines) == line_count_before:
                    missing.append(event_id)
            except (TypeError, ValueError) as exc:
                rejected.append(f"event[{index}]: {exc}")
        return MarketFeedResult(
            season=season, week=week, events_seen=len(events),
            lines=tuple(lines), events_without_odds=tuple(missing),
            rejected=tuple(rejected), retrieved_at=now,
        )

    @staticmethod
    def _text(value: object, field: str) -> str:
        if not isinstance(value, (str, int)) or isinstance(value, bool):
            raise ValueError(f"{field} is required")
        result = str(value).strip()
        if not result:
            raise ValueError(f"{field} is empty")
        return result

    @staticmethod
    def _optional_number(value: object, field: str) -> float | None:
        if value is None:
            return None
        if isinstance(value, bool) or not isinstance(value, (int, float, str)):
            raise ValueError(f"{field} must be numeric")
        try:
            number = float(value)
        except ValueError as exc:
            raise ValueError(f"{field} must be numeric") from exc
        if not math.isfinite(number):
            raise ValueError(f"{field} must be finite")
        return number

    @classmethod
    def _optional_pct(cls, value: object, field: str) -> float | None:
        number = cls._optional_number(value, field)
        if number is not None and not 0 <= number <= 100:
            raise ValueError(f"{field} must be between 0 and 100")
        return number

    @classmethod
    def _teams(cls, competitors: object) -> tuple[str, str]:
        if not isinstance(competitors, list):
            raise ValueError("competition competitors are missing")
        teams = {}
        for item in competitors:
            if not isinstance(item, Mapping):
                continue
            home_away = item.get("homeAway")
            team = item.get("team")
            if home_away in {"home", "away"} and isinstance(team, Mapping):
                teams[home_away] = cls._text(team.get("abbreviation"), f"{home_away} team abbreviation")
        if set(teams) != {"home", "away"}:
            raise ValueError("competition must identify home and away teams")
        return teams["home"], teams["away"]
