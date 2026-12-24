"""Fail-closed readiness gate for read-only fantasy shadow runs.

This module does not generate lineup advice or win probabilities. It decides
whether the required league truth and configured NFL evidence snapshots are
complete and fresh enough for a downstream shadow orchestrator to run.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Iterable

from .models import EvidenceStatus
from .yahoo_schedule import YahooScheduleResult


@dataclass(frozen=True)
class LeagueTruthSnapshot:
    league_key: str
    team_keys: tuple[str, ...]
    settings_verified: bool
    roster_team_keys: tuple[str, ...]
    standings_team_keys: tuple[str, ...]
    available_players_retrieved: bool
    schedule: YahooScheduleResult
    retrieved_at: datetime
    source: str = "yahoo"
    scoring_points_checked: int = 0
    scoring_points_mismatches: int = 0
    scoring_points_incomplete: int = 0
    target_week_matchup_count: int = 0
    target_week_matchup_incomplete_count: int = 0

    def __post_init__(self) -> None:
        if not self.league_key.strip() or not self.team_keys:
            raise ValueError("league key and expected team keys are required")
        if self.retrieved_at.tzinfo is None or self.retrieved_at.utcoffset() is None:
            raise ValueError("league truth retrieval timestamp must be timezone-aware")
        if len(set(self.team_keys)) != len(self.team_keys):
            raise ValueError("league truth team keys must be unique")
        if any(not key.startswith(self.league_key + ".t.") for key in self.team_keys):
            raise ValueError("every team key must belong to the exact league key")
        if min(self.scoring_points_checked, self.scoring_points_mismatches, self.scoring_points_incomplete, self.target_week_matchup_count, self.target_week_matchup_incomplete_count) < 0:
            raise ValueError("shadow readiness counts must be non-negative")


@dataclass(frozen=True)
class NFLSourceSnapshot:
    source_key: str
    evidence_status: EvidenceStatus
    retrieved_at: datetime
    record_count: int
    complete: bool
    source_name: str

    def __post_init__(self) -> None:
        if not self.source_key.strip() or not self.source_name.strip():
            raise ValueError("NFL source key and name are required")
        if self.retrieved_at.tzinfo is None or self.retrieved_at.utcoffset() is None:
            raise ValueError("NFL source retrieval timestamp must be timezone-aware")
        if self.record_count < 0:
            raise ValueError("record_count cannot be negative")


@dataclass(frozen=True)
class ShadowReadiness:
    league_key: str
    target_week: int
    evaluated_at: datetime
    ready: bool
    blockers: tuple[str, ...]
    warnings: tuple[str, ...]
    source_keys: tuple[str, ...]


def evaluate_shadow_readiness(
    *,
    league_key: str,
    target_week: int,
    expected_team_keys: Iterable[str],
    league_truth: LeagueTruthSnapshot | None,
    nfl_sources: Iterable[NFLSourceSnapshot],
    now: datetime,
    required_nfl_sources: Iterable[str] = (
        "injuries", "transactions", "usage", "weather", "markets", "contracts", "team_context"
    ),
    require_available_players: bool = False,
    max_age: timedelta = timedelta(hours=24),
) -> ShadowReadiness:
    """Allow shadow processing only when all requested truth gates pass."""
    if not league_key.strip():
        raise ValueError("league_key is required")
    if target_week < 1:
        raise ValueError("target_week must be positive")
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must be timezone-aware")
    if max_age.total_seconds() < 0:
        raise ValueError("max_age cannot be negative")

    now = now.astimezone(timezone.utc)
    expected = tuple(dict.fromkeys(str(key) for key in expected_team_keys))
    if not expected:
        raise ValueError("expected_team_keys cannot be empty")
    if any(not key.startswith(league_key + ".t.") for key in expected):
        raise ValueError("expected team keys must belong to the requested league")

    blockers: list[str] = []
    warnings: list[str] = []
    if league_truth is None:
        blockers.append("league_truth_snapshot_missing")
    else:
        if league_truth.league_key != league_key:
            blockers.append("league_key_mismatch")
        if set(league_truth.team_keys) != set(expected):
            blockers.append("expected_team_set_mismatch")
        if not league_truth.settings_verified:
            blockers.append("league_settings_unverified")
        if league_truth.scoring_points_checked < 10:
            blockers.append("yahoo_scoring_validation_sample_too_small")
        if league_truth.scoring_points_mismatches:
            blockers.append("yahoo_scoring_validation_mismatch")
        if league_truth.scoring_points_incomplete:
            blockers.append("yahoo_scoring_validation_incomplete")
        if league_truth.target_week_matchup_count == 0:
            blockers.append("target_week_matchups_missing")
        if league_truth.target_week_matchup_incomplete_count:
            blockers.append("target_week_matchup_baseline_incomplete")
        if set(league_truth.roster_team_keys) != set(expected):
            blockers.append("roster_coverage_incomplete")
        if set(league_truth.standings_team_keys) != set(expected):
            blockers.append("standings_coverage_incomplete")
        if require_available_players and not league_truth.available_players_retrieved:
            blockers.append("available_player_pool_missing")
        if not league_truth.schedule.complete:
            blockers.append("matchup_schedule_coverage_incomplete")
        if league_truth.schedule.requested_team_keys and set(
            league_truth.schedule.requested_team_keys
        ) != set(expected):
            blockers.append("schedule_team_set_mismatch")
        target_matchups = tuple(
            item for item in league_truth.schedule.matchups
            if item.week == target_week
        )
        target_team_appearances = [
            team_key
            for matchup in target_matchups
            for team_key in (matchup.home_team_key, matchup.away_team_key)
        ]
        if league_truth.target_week_matchup_count != len(target_matchups):
            blockers.append("target_week_matchup_count_mismatch")
        if (
            len(target_matchups) != len(expected) // 2
            or len(expected) % 2 != 0
            or set(target_team_appearances) != set(expected)
            or len(target_team_appearances) != len(set(target_team_appearances))
        ):
            blockers.append("target_week_schedule_coverage_incomplete")
        age = now - league_truth.retrieved_at.astimezone(timezone.utc)
        if age < timedelta(0):
            blockers.append("league_truth_timestamp_in_future")
        elif age > max_age:
            blockers.append("league_truth_snapshot_stale")
        if league_truth.source.casefold() != "yahoo":
            blockers.append("unexpected_league_truth_provider")

    source_map: dict[str, NFLSourceSnapshot] = {}
    for item in nfl_sources:
        if item.source_key in source_map:
            blockers.append(f"duplicate_nfl_source:{item.source_key}")
        source_map[item.source_key] = item

    required = tuple(dict.fromkeys(required_nfl_sources))
    for key in required:
        item = source_map.get(key)
        if item is None:
            blockers.append(f"required_nfl_source_missing:{key}")
            continue
        age = now - item.retrieved_at.astimezone(timezone.utc)
        if age < timedelta(0):
            blockers.append(f"nfl_source_timestamp_in_future:{key}")
        elif age > max_age:
            blockers.append(f"nfl_source_stale:{key}")
        if not item.complete or item.record_count == 0:
            blockers.append(f"nfl_source_incomplete_or_empty:{key}")
        if item.evidence_status is EvidenceStatus.UNKNOWN:
            blockers.append(f"nfl_source_evidence_unknown:{key}")
        elif item.evidence_status is EvidenceStatus.INFERRED:
            warnings.append(f"nfl_source_is_inferred:{key}")

    return ShadowReadiness(
        league_key=league_key,
        target_week=target_week,
        evaluated_at=now,
        ready=not blockers,
        blockers=tuple(dict.fromkeys(blockers)),
        warnings=tuple(dict.fromkeys(warnings)),
        source_keys=tuple(sorted(source_map)),
    )
