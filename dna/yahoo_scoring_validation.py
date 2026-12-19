"""Cross-check Yahoo-reported player points against league scoring modifiers."""
from __future__ import annotations

from dataclasses import dataclass

from .yahoo_api import YahooPlayerWeekPoint
from .yahoo_truth import YahooLeagueTruth


@dataclass(frozen=True)
class YahooScoringValidation:
    league_key: str
    player_key: str
    week: int
    reported_points: float | None
    recomputed_points: float | None
    delta: float | None
    status: str
    missing_stat_ids: tuple[str, ...]
    duplicate_stat_ids: tuple[str, ...]


def validate_yahoo_player_points(
    player: YahooPlayerWeekPoint,
    league: YahooLeagueTruth,
    *,
    tolerance: float = 0.05,
) -> YahooScoringValidation:
    if tolerance < 0:
        raise ValueError("tolerance must be non-negative")
    if player.league_key != league.league_key:
        raise ValueError("Yahoo player points belong to another league")
    if player.points is None:
        return YahooScoringValidation(
            league.league_key, player.player_key, player.week,
            None, None, None, "missing_reported_points", (), (),
        )
    values: dict[str, float] = {}
    duplicates: set[str] = set()
    for stat_id, raw_value in player.stats:
        if stat_id in values:
            duplicates.add(stat_id)
            continue
        try:
            values[stat_id] = float(raw_value)
        except (TypeError, ValueError):
            duplicates.add(stat_id)
    missing = tuple(sorted(
        rule.stat_id for rule in league.scoring_rules if rule.stat_id not in values
    ))
    if missing or duplicates:
        return YahooScoringValidation(
            league.league_key, player.player_key, player.week,
            player.points, None, None, "incomplete_stat_payload",
            missing, tuple(sorted(duplicates)),
        )
    total = 0.0
    try:
        for rule in league.scoring_rules:
            total += values[rule.stat_id] * float(rule.value)
    except (TypeError, ValueError):
        return YahooScoringValidation(
            league.league_key, player.player_key, player.week,
            player.points, None, None, "invalid_scoring_modifier",
            (), tuple(sorted(duplicates)),
        )
    delta = total - player.points
    return YahooScoringValidation(
        league.league_key, player.player_key, player.week,
        player.points, total, delta,
        "consistent" if abs(delta) <= tolerance else "mismatch",
        (), tuple(sorted(duplicates)),
    )
