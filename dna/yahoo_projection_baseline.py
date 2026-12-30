"""Rolling actual-point baselines from Yahoo's league-specific scoring context.

These are descriptive historical baselines, not calibrated projections or
start/sit recommendations. Missing player-week points remain missing.
"""
from collections.abc import Iterable
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from statistics import mean, pstdev

from .yahoo_api import YahooPlayerWeekPointsResult

@dataclass(frozen=True)
class YahooPlayerBaseline:
    league_key: str
    player_key: str
    sample_weeks: tuple[int, ...]
    sample_points: tuple[float, ...]
    average_points: float | None
    standard_deviation: float | None
    recent_change: float | None
    sample_size: int
    status: str
    confidence: str
    baseline_type: str = "rolling_actual_league_scoring"

def build_yahoo_rolling_baselines(
    results: Iterable[YahooPlayerWeekPointsResult],
    *,
    league_key: str,
    player_keys: Iterable[str],
    target_week: int,
    min_appearances: int = 3,
    max_appearances: int = 3,
) -> tuple[YahooPlayerBaseline, ...]:
    if not league_key.strip() or target_week < 1:
        raise ValueError("league_key and target_week are required")
    if min_appearances < 2 or max_appearances < min_appearances:
        raise ValueError("baseline appearance window is invalid")
    expected = tuple(dict.fromkeys(str(key) for key in player_keys))
    if not expected or any(not key.startswith(league_key.split(".", 1)[0] + ".p.") for key in expected):
        raise ValueError("player keys must belong to the requested Yahoo game")
    by_player: dict[str, list[tuple[int, float]]] = defaultdict(list)
    seen_weeks: set[tuple[str, int]] = set()
    for result in results:
        if result.league_key != league_key:
            raise ValueError("Yahoo points results contain another league")
        if result.week >= target_week:
            raise ValueError("historical baseline includes target/future week")
        for item in result.players:
            if item.league_key != league_key:
                raise ValueError("Yahoo player points belong to another league")
            if item.player_key not in expected:
                raise ValueError("Yahoo points result contains an unrequested player")
            if item.points is None:
                continue
            identity = (item.player_key, item.week)
            if identity in seen_weeks:
                raise ValueError("duplicate Yahoo player-week point record")
            seen_weeks.add(identity)
            by_player[item.player_key].append((item.week, item.points))

    output: list[YahooPlayerBaseline] = []
    for player_key in expected:
        ordered = sorted(by_player.get(player_key, ()), key=lambda item: item[0])
        sample = ordered[-max_appearances:]
        points = tuple(item[1] for item in sample)
        weeks = tuple(item[0] for item in sample)
        sufficient = len(sample) >= min_appearances
        output.append(YahooPlayerBaseline(
            league_key=league_key, player_key=player_key,
            sample_weeks=weeks, sample_points=points,
            average_points=mean(points) if sufficient else None,
            standard_deviation=pstdev(points) if sufficient else None,
            recent_change=(points[-1] - points[0]) if sufficient else None,
            sample_size=len(sample),
            status="baseline_available" if sufficient else "insufficient_history",
            confidence="low" if sufficient else "unknown",
        ))
    return tuple(output)
