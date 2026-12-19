"""Join current ESPN NFL games to stadiums and fetch kickoff weather.

Only pregame events are forecast. Completed/in-progress games are excluded;
unknown-state events with past kickoffs are held. A neutral/alternate venue
that does not match the home-team stadium mapping fails closed.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import re
from typing import Iterable

from .market_feed import MarketFeedResult, NFLMarketLine
from .stadium_registry import StadiumRegistryResult
from .weather_feed import (
    KickoffWeather, OpenMeteoStadiumWeatherAdapter, StadiumLocation,
)


@dataclass(frozen=True)
class GameWeatherForecast:
    event_id: str
    home_team: str
    away_team: str
    weather: KickoffWeather


@dataclass(frozen=True)
class WeatherBatchResult:
    forecasts: tuple[GameWeatherForecast, ...]
    expected_games: int
    rejected_events: tuple[str, ...]
    retrieved_at: datetime

    @property
    def complete(self) -> bool:
        return (
            self.expected_games > 0
            and len(self.forecasts) == self.expected_games
            and not self.rejected_events
        )


def _norm(value: str) -> str:
    return re.sub(r"[^a-z0-9]", "", value.casefold())


def _venue_matches(line: NFLMarketLine, stadium_name: str, city: str, state: str) -> bool:
    if not line.venue_city or not line.venue_state:
        return False
    city_match = _norm(line.venue_city) == _norm(city)
    name_match = bool(line.venue_name) and (
        _norm(line.venue_name) in _norm(stadium_name)
        or _norm(stadium_name) in _norm(line.venue_name)
    )
    if not city_match and not name_match:
        return False
    # A state mismatch is never ignored, even when the venue name matches.
    aliases = {
        "AL": "ALABAMA", "AK": "ALASKA", "AZ": "ARIZONA", "AR": "ARKANSAS",
        "CA": "CALIFORNIA", "CO": "COLORADO", "CT": "CONNECTICUT", "DE": "DELAWARE",
        "FL": "FLORIDA", "GA": "GEORGIA", "HI": "HAWAII", "ID": "IDAHO",
        "IL": "ILLINOIS", "IN": "INDIANA", "IA": "IOWA", "KS": "KANSAS",
        "KY": "KENTUCKY", "LA": "LOUISIANA", "ME": "MAINE", "MD": "MARYLAND",
        "MA": "MASSACHUSETTS", "MI": "MICHIGAN", "MN": "MINNESOTA", "MS": "MISSISSIPPI",
        "MO": "MISSOURI", "MT": "MONTANA", "NE": "NEBRASKA", "NV": "NEVADA",
        "NH": "NEW HAMPSHIRE", "NJ": "NEW JERSEY", "NM": "NEW MEXICO", "NY": "NEW YORK",
        "NC": "NORTH CAROLINA", "ND": "NORTH DAKOTA", "OH": "OHIO", "OK": "OKLAHOMA",
        "OR": "OREGON", "PA": "PENNSYLVANIA", "RI": "RHODE ISLAND", "SC": "SOUTH CAROLINA",
        "SD": "SOUTH DAKOTA", "TN": "TENNESSEE", "TX": "TEXAS", "UT": "UTAH",
        "VT": "VERMONT", "VA": "VIRGINIA", "WA": "WASHINGTON", "WV": "WEST VIRGINIA",
        "WI": "WISCONSIN", "WY": "WYOMING",
    }
    expected_state = aliases.get(state.upper(), state)
    actual_state = aliases.get(line.venue_state.upper(), line.venue_state)
    return _norm(expected_state) == _norm(actual_state)


def fetch_week_weather(
    market: MarketFeedResult,
    stadiums: StadiumRegistryResult,
    adapter: OpenMeteoStadiumWeatherAdapter,
    *,
    now: datetime,
) -> WeatherBatchResult:
    """Forecast each unstarted game once, using verified venue-to-home-stadium joins."""
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must be timezone-aware")
    now = now.astimezone(timezone.utc)
    if not market.complete:
        raise ValueError("market feed must be complete before it can drive the game-weather join")
    if not stadiums.complete:
        raise ValueError("current stadium registry is incomplete")
    # Multiple bookmakers may provide a line for one game; weather is per event.
    by_event: dict[str, NFLMarketLine] = {}
    for line in market.lines:
        by_event.setdefault(line.event_id, line)

    forecasts: list[GameWeatherForecast] = []
    rejected: list[str] = []
    expected_games = 0
    for event_id, line in sorted(by_event.items()):
        if line.game_state in {"post", "in"}:
            continue
        if line.game_state == "pre":
            pass
        elif line.game_state is None and line.game_date > now:
            pass
        else:
            rejected.append(f"{event_id}:game_state_or_kickoff_unknown")
            expected_games += 1
            continue
        expected_games += 1
        try:
            stadium = stadiums.for_team(line.home_team)
            if not _venue_matches(
                line, stadium.stadium, stadium.city, stadium.state
            ):
                raise ValueError("ESPN venue does not match current home stadium mapping")
            location = StadiumLocation(
                stadium=stadium.stadium,
                latitude=stadium.latitude,
                longitude=stadium.longitude,
                roof=stadium.roof,
            )
            forecast = adapter.fetch_kickoff_weather(location, line.game_date)
            forecasts.append(GameWeatherForecast(
                event_id=event_id,
                home_team=line.home_team,
                away_team=line.away_team,
                weather=forecast,
            ))
        except Exception as exc:
            detail = str(exc).replace("\\n", " ").replace("\\r", " ")[:120]
            rejected.append(f"{event_id}:{type(exc).__name__}:{detail}")

    return WeatherBatchResult(
        forecasts=tuple(forecasts),
        expected_games=expected_games,
        rejected_events=tuple(rejected),
        retrieved_at=now,
    )
