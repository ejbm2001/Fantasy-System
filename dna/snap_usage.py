"""Descriptive player usage trends from game-level snap counts.

These are role/participation observations across the player's last N recorded
appearances, not projections. Missing games are never converted to zero snaps.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from statistics import mean
from collections.abc import Iterable

from .models import EvidenceStatus
from .snap_counts_feed import SnapCountRecord


@dataclass(frozen=True)
class SnapUsageTrend:
    player_id: str
    player_name: str
    team: str
    position: str
    sample_game_ids: tuple[str, ...]
    sample_weeks: tuple[int, ...]
    offense_pct_values: tuple[float, ...]
    defense_pct_values: tuple[float, ...]
    special_teams_pct_values: tuple[float, ...]
    offense_pct_change: float
    defense_pct_change: float
    special_teams_pct_change: float
    average_offense_pct: float
    average_defense_pct: float
    role_signal: str
    sample_size: int
    evidence_status: EvidenceStatus = EvidenceStatus.INFERRED


def build_snap_usage_trends(
    records: Iterable[SnapCountRecord],
    *,
    min_appearances: int = 3,
    rising_threshold: float = 0.15,
) -> tuple[SnapUsageTrend, ...]:
    """Compute last-N recorded-appearance trends, grouped by player and team."""
    if min_appearances < 2:
        raise ValueError("min_appearances must be at least two")
    if not 0 < rising_threshold <= 1:
        raise ValueError("rising_threshold must be in (0, 1]")
    grouped: dict[tuple[int, str, str, str], list[SnapCountRecord]] = defaultdict(list)
    for record in records:
        if not record.identity_verified or record.position.upper() in {"", "UNKNOWN", "UNK", "NA"}:
            continue
        grouped[(
            record.season, record.game_type, record.pfr_player_id, record.team
        )].append(record)

    output: list[SnapUsageTrend] = []
    for (_, _, player_id, team), items in grouped.items():
        ordered = sorted(items, key=lambda item: (item.week, item.game_id))
        # The source is one row per player/game. A duplicate week is not silently
        # collapsed because it may indicate a feed or identity conflict.
        weeks = [item.week for item in ordered]
        if len(weeks) != len(set(weeks)):
            continue
        sample = ordered[-min_appearances:]
        if len(sample) < min_appearances:
            continue
        offense = tuple(item.offense_pct for item in sample)
        defense = tuple(item.defense_pct for item in sample)
        special = tuple(item.special_teams_pct for item in sample)
        position = sample[-1].position.upper()
        if position in {"QB", "RB", "FB", "WR", "TE"}:
            primary_delta = offense[-1] - offense[0]
        elif position in {"DE", "DT", "NT", "DL", "LB", "CB", "S", "FS", "SS", "DB"}:
            primary_delta = defense[-1] - defense[0]
        elif position in {"K", "P"}:
            primary_delta = special[-1] - special[0]
        else:
            primary_delta = offense[-1] - offense[0]
        signal = (
            "increasing" if primary_delta >= rising_threshold
            else "decreasing" if primary_delta <= -rising_threshold
            else "stable"
        )
        output.append(SnapUsageTrend(
            player_id=player_id,
            player_name=sample[-1].player_name,
            team=team,
            position=position,
            sample_game_ids=tuple(item.game_id for item in sample),
            sample_weeks=tuple(item.week for item in sample),
            offense_pct_values=offense,
            defense_pct_values=defense,
            special_teams_pct_values=special,
            offense_pct_change=offense[-1] - offense[0],
            defense_pct_change=defense[-1] - defense[0],
            special_teams_pct_change=special[-1] - special[0],
            average_offense_pct=mean(offense),
            average_defense_pct=mean(defense),
            role_signal=signal,
            sample_size=len(sample),
        ))
    return tuple(sorted(output, key=lambda item: (item.team, item.player_name, item.player_id)))
