"""Provider-neutral NFL player-game statistics ingestion and polling contracts.

Adapters must authenticate and fetch externally. This module validates and
persists normalized observations; it does not contact any vendor itself.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from hashlib import sha256
import math
from collections.abc import Callable, Iterable
from typing import Protocol

from .warehouse import HistoricalWarehouse

METRIC_UNITS = {
    "snap_count": "snaps",
    "offensive_snaps": "snaps",
    "snap_share": "percent",
    "routes_run": "routes",
    "route_participation": "percent",
    "targets": "targets",
    "receptions": "receptions",
    "carries": "carries",
    "rush_yards": "yards",
    "receiving_yards": "yards",
    "air_yards": "yards",
    "red_zone_touches": "touches",
    "red_zone_targets": "targets",
    "goal_line_carries": "carries",
    "pass_attempts": "attempts",
    "pass_completions": "completions",
    "pass_yards": "yards",
    "pass_tds": "touchdowns",
    "rush_tds": "touchdowns",
    "receiving_tds": "touchdowns",
    "fumbles_lost": "fumbles",
}

def _timestamp(value: str, name: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError(f"{name} must include a timezone.")
    return parsed


@dataclass(frozen=True)
class PlayerGameStats:
    provider_id: str
    source_event_id: str
    source_url: str
    player_id: str
    player_name: str
    team_id: str
    team_name: str
    opponent_id: str
    opponent_name: str
    game_id: str
    event_at: str
    retrieved_at: str
    season: int
    week: int
    metrics: tuple[tuple[str, float], ...]
    observed_at: str | None = None

    def validate(self, expected_provider: str) -> None:
        required = (self.provider_id, self.source_event_id, self.source_url,
                    self.player_id, self.player_name, self.team_id, self.team_name,
                    self.opponent_id, self.opponent_name, self.game_id)
        if any(not item.strip() for item in required):
            raise ValueError("Provider, source, player, team, opponent and game identity are required.")
        if self.provider_id != expected_provider:
            raise ValueError("Observation provider does not match the adapter identity.")
        _timestamp(self.event_at, "event_at")
        _timestamp(self.retrieved_at, "retrieved_at")
        if self.observed_at is None:
            raise ValueError("Source-observation timestamp is required for player-game stats.")
        observed = _timestamp(self.observed_at, "observed_at")
        if observed > _timestamp(self.retrieved_at, "retrieved_at"):
            raise ValueError("observed_at cannot be later than retrieved_at.")
        if observed < _timestamp(self.event_at, "event_at"):
            raise ValueError("observed_at cannot precede the game event.")
        if _timestamp(self.retrieved_at, "retrieved_at") < _timestamp(self.event_at, "event_at"):
            raise ValueError("A game-stat observation cannot be retrieved before the game event.")
        if self.season < 2000 or not 1 <= self.week <= 18:
            raise ValueError("Season or NFL week is outside supported bounds.")
        if not self.metrics:
            raise ValueError("At least one player-game metric is required.")
        seen = set()
        for metric, value in self.metrics:
            if metric not in METRIC_UNITS:
                raise ValueError(f"Unsupported player-game metric: {metric}")
            if metric in seen:
                raise ValueError(f"Duplicate metric: {metric}")
            if (
                isinstance(value, bool)
                or not isinstance(value, (int, float))
                or not math.isfinite(float(value))
                or value < 0
            ):
                raise ValueError(f"Metric {metric} must be a finite, non-negative number.")
            if metric.endswith("_share") or metric.endswith("_participation"):
                if value > 100:
                    raise ValueError(f"{metric} must be expressed as a percentage from 0 to 100.")
            seen.add(metric)


class PlayerGameStatsAdapter(Protocol):
    """Contract for an authorized provider-specific adapter."""

    provider_id: str

    def fetch_player_game_stats(self, *, as_of: str) -> Iterable[PlayerGameStats]:
        """Return normalized records and preserve source retrieval timestamps."""
        ...


def _stable_id(*parts: str) -> str:
    return sha256("|".join(parts).encode("utf-8")).hexdigest()


def ingest_player_game_stats(adapter: PlayerGameStatsAdapter,
                             warehouse: HistoricalWarehouse, *,
                             as_of: str) -> dict:
    """Fetch once, validate, persist snapshots/facts, and report rejects.

    A provider/source-event retry with identical content is idempotent.
    Changed content under the same source-event ID is rejected; corrections
    must arrive as separately identified, provenance-linked source events.
    """
    _timestamp(as_of, "as_of")
    provider_id = getattr(adapter, "provider_id", "")
    if not provider_id or not provider_id.strip():
        raise ValueError("Adapter must declare provider_id.")
    accepted = rejected = fact_count = 0
    errors: list[dict] = []
    for index, record in enumerate(adapter.fetch_player_game_stats(as_of=as_of)):
        try:
            record.validate(provider_id)
            if _timestamp(record.retrieved_at, "retrieved_at") > _timestamp(as_of, "as_of"):
                raise ValueError("Observation retrieval time is later than the ingestion cutoff.")
            payload = asdict(record)
            snapshot_id = _stable_id(provider_id, record.source_event_id)
            warehouse.append_snapshot(
                snapshot_id=snapshot_id, provider_id=provider_id,
                source_event_id=record.source_event_id,
                retrieved_at=record.retrieved_at, payload=payload)
            for metric, value in record.metrics:
                fact_id = _stable_id(snapshot_id, record.player_id, metric, record.event_at)
                warehouse.append_fact(
                    fact_id=fact_id, snapshot_id=snapshot_id,
                    entity_type="player", entity_id=record.player_id,
                    entity_name=record.player_name, metric=metric, value=float(value),
                    unit=METRIC_UNITS[metric], event_at=record.event_at,
                    retrieved_at=record.retrieved_at, observed_at=record.observed_at, season=record.season, week=record.week)
                fact_count += 1
            accepted += 1
        except Exception as exc:
            rejected += 1
            errors.append({"record_index": index, "reason": str(exc)})
    return {
        "provider_id": provider_id,
        "as_of": as_of,
        "records_received": accepted + rejected,
        "records_accepted": accepted,
        "records_rejected": rejected,
        "facts_written": fact_count,
        "errors": errors,
        "status": "completed_with_rejections" if rejected else "completed",
    }


@dataclass
class _ScheduledJob:
    job_id: str
    interval_seconds: int
    callback: Callable[[str], object]
    last_success_at: datetime | None = None


class IntervalScheduler:
    """Small host-driven scheduler; call run_due from an application's worker.

    It deliberately does not create background threads or claim autonomous
    monitoring. A production host supplies process supervision and persistence.
    """

    def __init__(self):
        self._jobs: dict[str, _ScheduledJob] = {}
        self._running: set[str] = set()

    def register(self, job_id: str, interval_seconds: int,
                 callback: Callable[[str], object]) -> None:
        if not job_id.strip() or interval_seconds < 1:
            raise ValueError("A job ID and positive interval are required.")
        if job_id in self._jobs:
            raise ValueError("Job IDs must be unique.")
        self._jobs[job_id] = _ScheduledJob(job_id, interval_seconds, callback)

    def run_due(self, *, now: str) -> list[dict]:
        reference = _timestamp(now, "now")
        results = []
        for job in self._jobs.values():
            due = (job.last_success_at is None or
                   reference - job.last_success_at >= timedelta(seconds=job.interval_seconds))
            if not due or job.job_id in self._running:
                continue
            self._running.add(job.job_id)
            try:
                result = job.callback(now)
                job.last_success_at = reference
                results.append({"job_id": job.job_id, "status": "success", "result": result})
            except Exception as exc:
                results.append({"job_id": job.job_id, "status": "error", "error": str(exc)})
            finally:
                self._running.discard(job.job_id)
        return results
