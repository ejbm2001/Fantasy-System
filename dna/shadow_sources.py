"""Adapters that convert normalized feed results into readiness-gate snapshots."""
from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime, timezone

from .models import EvidenceStatus
from .shadow_readiness import NFLSourceSnapshot
from .snap_counts_feed import SnapCountsResult
from .player_stats_feed import PlayerStatsResult
from .transaction_feed import TransactionFeedResult
from .market_feed import MarketFeedResult
from .team_standings_feed import TeamStandingsResult
from .weather_feed import KickoffWeather


def _status(values: Iterable[EvidenceStatus]) -> EvidenceStatus:
    statuses = tuple(values)
    if not statuses:
        return EvidenceStatus.UNKNOWN
    if EvidenceStatus.UNKNOWN in statuses:
        return EvidenceStatus.UNKNOWN
    if EvidenceStatus.INFERRED in statuses:
        return EvidenceStatus.INFERRED
    return EvidenceStatus.VERIFIED


def _snapshot(
    source_key: str,
    source_name: str,
    retrieved_at: datetime,
    record_count: int,
    complete: bool,
    evidence_status: EvidenceStatus,
) -> NFLSourceSnapshot:
    if retrieved_at.tzinfo is None or retrieved_at.utcoffset() is None:
        raise ValueError("source retrieval time must be timezone-aware")
    return NFLSourceSnapshot(
        source_key=source_key,
        source_name=source_name,
        retrieved_at=retrieved_at.astimezone(timezone.utc),
        record_count=record_count,
        complete=complete,
        evidence_status=evidence_status,
    )


def snapshot_from_injuries(
    records: Iterable[object], *, retrieved_at: datetime, complete: bool
) -> NFLSourceSnapshot:
    rows = tuple(records)
    return _snapshot(
        "injuries", "nflverse-injury-reports", retrieved_at, len(rows),
        complete and bool(rows),
        _status(
            getattr(getattr(item, "evidence", None), "status", getattr(item, "status", EvidenceStatus.UNKNOWN))
            for item in rows
        ),
    )


def snapshot_from_contracts(
    records: Iterable[object], *, retrieved_at: datetime, complete: bool
) -> NFLSourceSnapshot:
    rows = tuple(records)
    return _snapshot(
        "contracts", "nflverse-historical-contracts", retrieved_at, len(rows),
        complete and bool(rows),
        _status(getattr(item, "evidence").status for item in rows),
    )


def snapshot_from_snap_counts(result: SnapCountsResult) -> NFLSourceSnapshot:
    return _snapshot(
        "usage", "nflverse-pfr-snap-counts", result.retrieved_at,
        len(result.records), result.complete,
        _status(item.evidence.status for item in result.records),
    )



def snapshot_from_usage(
    snap_counts: SnapCountsResult, player_stats: PlayerStatsResult
) -> NFLSourceSnapshot:
    retrieved_at = min(snap_counts.retrieved_at, player_stats.retrieved_at)
    statuses = (
        *(item.evidence.status for item in snap_counts.records),
        *(item.evidence.status for item in player_stats.records),
    )
    return _snapshot(
        "usage", "nflverse-snap-counts+weekly-player-stats", retrieved_at,
        len(snap_counts.records) + len(player_stats.records),
        snap_counts.complete and player_stats.complete,
        _status(statuses),
    )


def snapshot_from_transactions(result: TransactionFeedResult) -> NFLSourceSnapshot:
    return _snapshot(
        "transactions", "espn-public-nfl-transactions", result.retrieved_at,
        len(result.transactions), result.complete,
        _status(item.evidence.status for item in result.transactions),
    )


def snapshot_from_markets(result: MarketFeedResult) -> NFLSourceSnapshot:
    return _snapshot(
        "markets", "espn-public-market-lines", result.retrieved_at,
        len(result.lines), result.complete,
        _status(item.evidence.status for item in result.lines),
    )



def snapshot_from_team_standings(result: TeamStandingsResult) -> NFLSourceSnapshot:
    return _snapshot(
        "team_context", "espn-public-nfl-standings", result.retrieved_at,
        len(result.teams), result.complete,
        _status(item.evidence.status for item in result.teams),
    )


def snapshot_from_weather(
    forecasts: Iterable[KickoffWeather], *, expected_games: int, retrieved_at: datetime
) -> NFLSourceSnapshot:
    rows = tuple(forecasts)
    if expected_games < 1:
        raise ValueError("expected_games must be positive")
    if not rows:
        return _snapshot(
            "weather", "open-meteo-stadium-forecast", retrieved_at,
            0, False, EvidenceStatus.UNKNOWN,
        )
    oldest = min(item.retrieved_at for item in rows)
    complete = len(rows) == expected_games
    return _snapshot(
        "weather", "open-meteo-stadium-forecast", oldest, len(rows),
        complete, _status(item.evidence.status for item in rows),
    )
