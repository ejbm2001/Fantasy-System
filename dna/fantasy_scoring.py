"""Evidence-locked custom scoring for historical player stat lines.

Only explicitly mapped Yahoo scoring categories are calculated. Unsupported
active categories or missing source fields yield no total, never a partial score.
"""
from __future__ import annotations

from dataclasses import dataclass
import re

from .player_stats_feed import PlayerUsageRecord
from .yahoo_truth import YahooLeagueTruth, YahooScoringRule


@dataclass(frozen=True)
class FantasyScoreResult:
    player_id: str
    league_key: str
    points: float | None
    status: str
    scored_categories: tuple[str, ...]
    missing_categories: tuple[str, ...]
    unsupported_categories: tuple[str, ...]


def _norm(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", value.casefold()).strip()


FIELD_ALIASES = {
    "passing yards": "passing_yards",
    "pass yards": "passing_yards",
    "passing yds": "passing_yards",
    "pass yds": "passing_yards",
    "passing touchdowns": "passing_tds",
    "passing touchdown": "passing_tds",
    "passing tds": "passing_tds",
    "pass td": "passing_tds",
    "interceptions": "interceptions",
    "interception": "interceptions",
    "int": "interceptions",
    "rushing yards": "rushing_yards",
    "rush yards": "rushing_yards",
    "rushing yds": "rushing_yards",
    "rush yds": "rushing_yards",
    "rushing touchdowns": "rushing_tds",
    "rushing touchdown": "rushing_tds",
    "rushing tds": "rushing_tds",
    "rush td": "rushing_tds",
    "receptions": "receptions",
    "reception": "receptions",
    "rec": "receptions",
    "receiving yards": "receiving_yards",
    "receiving yds": "receiving_yards",
    "rec yards": "receiving_yards",
    "rec yds": "receiving_yards",
    "receiving touchdowns": "receiving_tds",
    "receiving touchdown": "receiving_tds",
    "receiving tds": "receiving_tds",
    "rec td": "receiving_tds",
    "passing completions": "completions",
    "completions": "completions",
    "pass completions": "completions",
    "passing attempts": "attempts",
    "pass attempts": "attempts",
    "attempts": "attempts",
    "sacks": "sacks",
    "quarterback sacks": "sacks",
    "special teams touchdowns": "special_teams_tds",
    "special teams td": "special_teams_tds",
    "passing 2 point conversions": "passing_2pt_conversions",
    "passing two point conversions": "passing_2pt_conversions",
    "rushing 2 point conversions": "rushing_2pt_conversions",
    "rushing two point conversions": "rushing_2pt_conversions",
    "receiving 2 point conversions": "receiving_2pt_conversions",
    "receiving two point conversions": "receiving_2pt_conversions",
}
BONUS_RULES = {
    "300 plus passing yards": ("passing_yards", 300),
    "300 passing yards": ("passing_yards", 300),
    "180 plus rushing yards": ("rushing_yards", 180),
    "180 rushing yards": ("rushing_yards", 180),
    "100 plus receiving yards": ("receiving_yards", 100),
    "100 receiving yards": ("receiving_yards", 100),
}


def _position_type(position: str) -> str:
    normalized = position.upper()
    if normalized in {"K", "P"}:
        return "K"
    if normalized in {"QB", "RB", "FB", "WR", "TE", "OL"}:
        return "O"
    if normalized in {"DE", "DT", "NT", "DL", "LB", "CB", "S", "FS", "SS", "DB"}:
        return "DT"
    return "UNKNOWN"


def _field_value(record: PlayerUsageRecord, field: str) -> float | None:
    if field == "fumbles_lost":
        values = (
            record.sack_fumbles_lost,
            record.rushing_fumbles_lost,
            record.receiving_fumbles_lost,
        )
        return sum(values) if all(value is not None for value in values) else None
    if field == "two_point_conversions":
        values = (
            record.passing_2pt_conversions,
            record.rushing_2pt_conversions,
            record.receiving_2pt_conversions,
        )
        return sum(values) if all(value is not None for value in values) else None
    value = getattr(record, field, None)
    return float(value) if value is not None else None


def _applicable(rule: YahooScoringRule, player_position_type: str) -> bool:
    if not rule.position_types:
        return True
    return player_position_type in rule.position_types


def score_player_game(
    record: PlayerUsageRecord, league: YahooLeagueTruth
) -> FantasyScoreResult:
    """Calculate a complete historical player score under one league's rules."""
    player_type = _position_type(record.position)
    scored: list[str] = []
    missing: list[str] = []
    unsupported: list[str] = []
    total = 0.0
    applicable_rules = [
        rule for rule in league.scoring_rules if _applicable(rule, player_type)
    ]
    if not applicable_rules:
        return FantasyScoreResult(
            record.player_id, league.league_key, None, "unsupported_position",
            (), (), ("no scoring rules apply to this player position",),
        )

    for rule in applicable_rules:
        name = _norm(rule.name)
        display = _norm(rule.display_name)
        category = rule.name
        field = FIELD_ALIASES.get(name) or FIELD_ALIASES.get(display)
        bonus = BONUS_RULES.get(name) or BONUS_RULES.get(display)
        if bonus is not None:
            value = _field_value(record, bonus[0])
            if value is None:
                missing.append(category)
                continue
            points_value = 1.0 if value >= bonus[1] else 0.0
        elif field == "fumbles_lost":
            value = _field_value(record, field)
            if value is None:
                missing.append(category)
                continue
            points_value = value
        elif name in {"fumbles lost", "fumble lost"} or display in {"fum lost", "fumbles lost"}:
            value = _field_value(record, "fumbles_lost")
            if value is None:
                missing.append(category)
                continue
            points_value = value
        elif name in {"two point conversions", "2 point conversions", "two point conversion"}:
            value = _field_value(record, "two_point_conversions")
            if value is None:
                missing.append(category)
                continue
            points_value = value
        elif field is not None:
            value = _field_value(record, field)
            if value is None:
                missing.append(category)
                continue
            points_value = value
        else:
            unsupported.append(category)
            continue
        try:
            modifier = float(rule.value)
        except (TypeError, ValueError):
            unsupported.append(category)
            continue
        total += points_value * modifier
        scored.append(category)

    if unsupported or missing:
        status = "incomplete"
        points = None
    else:
        status = "complete"
        points = total
    return FantasyScoreResult(
        player_id=record.player_id, league_key=league.league_key,
        points=points, status=status,
        scored_categories=tuple(scored),
        missing_categories=tuple(missing),
        unsupported_categories=tuple(unsupported),
    )
