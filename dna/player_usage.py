"""Descriptive recent player usage trends from nflverse weekly stats.

Trends use each player's last N recorded appearances. Missing weeks and blank
statistics are never converted to zero; unresolved GSIS identities are excluded.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from statistics import mean
from collections.abc import Iterable

from .models import EvidenceStatus
from .player_stats_feed import PlayerUsageRecord

@dataclass(frozen=True)
class PlayerUsageTrend:
    player_id: str
    player_name: str
    team: str
    position: str
    sample_weeks: tuple[int, ...]
    targets: tuple[float | None, ...]
    carries: tuple[float | None, ...]
    target_shares: tuple[float | None, ...]
    air_yards_shares: tuple[float | None, ...]
    wopr_values: tuple[float | None, ...]
    target_share_change: float | None
    target_volume_change: float | None
    carry_volume_change: float | None
    average_targets: float | None
    average_carries: float | None
    average_wopr: float | None
    role_signal: str
    sample_size: int
    evidence_status: EvidenceStatus = EvidenceStatus.INFERRED

def _change(values: tuple[float | None, ...]) -> float | None:
    known = [value for value in values if value is not None]
    if len(known) < 2:
        return None
    return known[-1] - known[0]

def _average(values: tuple[float | None, ...]) -> float | None:
    known = [value for value in values if value is not None]
    return mean(known) if known else None

def build_player_usage_trends(
    records: Iterable[PlayerUsageRecord],
    *,
    min_appearances: int = 3,
    target_share_threshold: float = 0.10,
    volume_threshold: float = 3.0,
) -> tuple[PlayerUsageTrend, ...]:
    """Compute week-level target/carry trends without imputing absent games."""
    if min_appearances < 2:
        raise ValueError("min_appearances must be at least two")
    if not 0 < target_share_threshold <= 1 or volume_threshold < 0:
        raise ValueError("usage trend thresholds are invalid")
    grouped: dict[tuple[int, str, str, str], list[PlayerUsageRecord]] = defaultdict(list)
    for record in records:
        if (
            not record.identity_verified
            or record.position.upper() in {"", "UNKNOWN", "UNK", "NA"}
            or record.team.upper() in {"", "UNKNOWN", "UNK", "NA"}
            or record.player_name.upper() in {"", "UNKNOWN", "UNK", "NA"}
        ):
            continue
        grouped[(
            record.season, record.season_type, record.player_id, record.team
        )].append(record)

    output: list[PlayerUsageTrend] = []
    for (_, _, player_id, team), items in grouped.items():
        ordered = sorted(items, key=lambda item: item.week)
        weeks = [item.week for item in ordered]
        if len(weeks) != len(set(weeks)):
            continue
        sample = ordered[-min_appearances:]
        if len(sample) < min_appearances:
            continue
        targets = tuple(item.targets for item in sample)
        carries = tuple(item.carries for item in sample)
        target_shares = tuple(
            item.target_share if item.target_share is not None and 0 <= item.target_share <= 1 else None
            for item in sample
        )
        air_shares = tuple(
            item.air_yards_share if item.air_yards_share is not None and 0 <= item.air_yards_share <= 1 else None
            for item in sample
        )
        wopr = tuple(item.wopr for item in sample)
        target_change = _change(target_shares)
        target_volume_change = _change(targets)
        carry_volume_change = _change(carries)
        position = sample[-1].position.upper()
        if position in {"WR", "TE"}:
            primary_change = target_change
            threshold = target_share_threshold
        elif position in {"QB", "RB", "FB"}:
            candidates = [
                (target_change, target_share_threshold),
                (carry_volume_change, volume_threshold),
            ]
            candidates = [item for item in candidates if item[0] is not None]
            if candidates:
                primary_change, threshold = max(candidates, key=lambda item: abs(item[0]))
            else:
                primary_change, threshold = None, volume_threshold
        else:
            primary_change = target_volume_change
            threshold = volume_threshold
        signal = (
            "insufficient_signal" if primary_change is None
            else "increasing" if primary_change >= threshold
            else "decreasing" if primary_change <= -threshold
            else "stable"
        )
        output.append(PlayerUsageTrend(
            player_id=player_id, player_name=sample[-1].player_name,
            team=team, position=position,
            sample_weeks=tuple(item.week for item in sample),
            targets=targets, carries=carries, target_shares=target_shares,
            air_yards_shares=air_shares, wopr_values=wopr,
            target_share_change=target_change,
            target_volume_change=target_volume_change,
            carry_volume_change=carry_volume_change,
            average_targets=_average(targets), average_carries=_average(carries),
            average_wopr=_average(wopr), role_signal=signal,
            sample_size=len(sample),
        ))
    return tuple(sorted(output, key=lambda item: (item.team, item.player_name, item.player_id)))
