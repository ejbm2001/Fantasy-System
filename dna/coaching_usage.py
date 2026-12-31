"""Measured player usage trends and evidence-backed coaching signals.

Usage changes are descriptive leading indicators, not forecasts or claims of
coaching intent. Every conclusion remains an inference requiring review.
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from statistics import fmean

from .models import EvidenceRecord, EvidenceStatus

USAGE_METRICS = frozenset({
    "snap_share", "route_participation", "target_share",
    "carries_per_game", "targets_per_game", "red_zone_touches_per_game",
    "goal_line_touches_per_game",
})
DEFAULT_THRESHOLDS = {
    "snap_share": 0.08,
    "route_participation": 0.08,
    "target_share": 0.05,
    "carries_per_game": 2.0,
    "targets_per_game": 1.5,
    "red_zone_touches_per_game": 0.75,
    "goal_line_touches_per_game": 0.5,
}


@dataclass(frozen=True)
class UsageObservation:
    player_name: str
    team: str
    game_id: str
    occurred_at: datetime
    metrics: Mapping[str, float]
    evidence: EvidenceRecord

    def __post_init__(self) -> None:
        if not all(value.strip() for value in (self.player_name, self.team, self.game_id)):
            raise ValueError("player, team, and game_id are required")
        if self.occurred_at.tzinfo is None or self.occurred_at.utcoffset() is None:
            raise ValueError("occurred_at must be timezone-aware")
        if self.evidence.observed_at is None:
            raise ValueError("usage evidence requires an explicit source observed_at timestamp")
        if not self.metrics:
            raise ValueError("at least one usage metric is required")
        unknown = set(self.metrics) - USAGE_METRICS
        if unknown:
            raise ValueError(f"unsupported usage metrics: {', '.join(sorted(unknown))}")
        for name, value in self.metrics.items():
            if not isinstance(value, (int, float)) or isinstance(value, bool):
                raise ValueError(f"{name} must be numeric")
            if value < 0:
                raise ValueError(f"{name} cannot be negative")
            if name in {"snap_share", "route_participation", "target_share"} and value > 1:
                raise ValueError(f"{name} must be between 0 and 1")


@dataclass(frozen=True)
class UsageTrend:
    player_name: str
    team: str
    metric: str
    baseline_value: float
    recent_value: float
    absolute_change: float
    threshold: float
    direction: str
    status: EvidenceStatus
    evidence_ids: tuple[str, ...]
    review_required: bool
    reasons: tuple[str, ...]


@dataclass(frozen=True)
class CoachingSignal:
    signal_id: str
    team: str
    coach_or_coordinator: str
    observed_change: str
    possible_usage_implication: str
    observed_at: datetime
    evidence: tuple[EvidenceRecord, ...]

    def __post_init__(self) -> None:
        if not all(value.strip() for value in (
            self.signal_id, self.team, self.coach_or_coordinator,
            self.observed_change, self.possible_usage_implication,
        )):
            raise ValueError("coaching signal identity and descriptions are required")
        if self.observed_at.tzinfo is None or self.observed_at.utcoffset() is None:
            raise ValueError("observed_at must be timezone-aware")
        if not self.evidence:
            raise ValueError("coaching signal must include evidence")


@dataclass(frozen=True)
class CoachingAssessment:
    signal_id: str
    status: EvidenceStatus
    latest_retrieval_at: datetime
    review_required: bool
    reasons: tuple[str, ...]


def analyze_usage_change(
    baseline: Iterable[UsageObservation],
    recent: Iterable[UsageObservation],
    *,
    now: datetime,
    min_games: int = 2,
    max_evidence_age: timedelta = timedelta(days=14),
    thresholds: Mapping[str, float] | None = None,
) -> tuple[UsageTrend, ...]:
    """Compare two windows for one player; output descriptive inferred trends."""
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must be timezone-aware")
    if min_games < 1:
        raise ValueError("min_games must be at least one")
    if max_evidence_age.total_seconds() < 0:
        raise ValueError("max_evidence_age cannot be negative")
    baseline, recent = tuple(baseline), tuple(recent)
    if len(baseline) < min_games or len(recent) < min_games:
        raise ValueError("insufficient games in baseline or recent window")
    all_rows = baseline + recent
    identities = {(row.player_name.casefold(), row.team.casefold()) for row in all_rows}
    if len(identities) != 1:
        raise ValueError("usage windows must belong to the same player and team")
    if len({row.game_id for row in baseline}) != len(baseline):
        raise ValueError("duplicate game_id in baseline window")
    game_ids = [row.game_id for row in all_rows]
    if len(set(game_ids)) != len(game_ids):
        raise ValueError("duplicate game_id across usage windows")
    baseline_times = [row.occurred_at.astimezone(UTC) for row in baseline]
    recent_times = [row.occurred_at.astimezone(UTC) for row in recent]
    if max(baseline_times) >= min(recent_times):
        raise ValueError("baseline window must occur strictly before recent window")
    now = now.astimezone(UTC)
    if any(row.occurred_at.astimezone(UTC) > now for row in all_rows):
        raise ValueError("usage observations cannot occur in the future")
    if any(row.evidence.observed_at.astimezone(UTC) > now for row in all_rows):
        raise ValueError("source observations cannot occur in the future")
    limits = dict(DEFAULT_THRESHOLDS)
    if thresholds:
        for metric, value in thresholds.items():
            if metric not in USAGE_METRICS or value < 0:
                raise ValueError(f"invalid threshold for {metric}")
            limits[metric] = float(value)
    metrics = set.intersection(*(set(row.metrics) for row in all_rows))
    if not metrics:
        raise ValueError("usage windows must share at least one metric")
    results = []
    for metric in sorted(metrics):
        before = fmean(row.metrics[metric] for row in baseline)
        after = fmean(row.metrics[metric] for row in recent)
        change = after - before
        evidence = tuple(row.evidence for row in all_rows)
        retrieval_times = [item.retrieved_at.astimezone(UTC) for item in evidence]
        observed_times = [item.observed_at.astimezone(UTC) for item in evidence]
        stale = any(now - observed_at > max_evidence_age for observed_at in observed_times)
        future = (any(retrieved_at > now for retrieved_at in retrieval_times)
                  or any(observed_at > now for observed_at in observed_times))
        unknown = any(item.status is EvidenceStatus.UNKNOWN for item in evidence)
        reasons = []
        if stale:
            reasons.append("stale source-observed usage evidence")
        if future:
            reasons.append("future-dated usage evidence")
        if unknown:
            reasons.append("unknown usage evidence")
        threshold = limits[metric]
        meaningful = abs(change) >= threshold
        if not meaningful:
            continue
        if stale or future or unknown:
            status = EvidenceStatus.UNKNOWN
            reasons.append("trend held from promotion")
        else:
            # Even verified statistics do not verify a future role change.
            status = EvidenceStatus.INFERRED
            reasons.append("observed usage change; future role impact is inferred")
        results.append(UsageTrend(
            player_name=recent[-1].player_name,
            team=recent[-1].team,
            metric=metric,
            baseline_value=round(before, 4),
            recent_value=round(after, 4),
            absolute_change=round(change, 4),
            threshold=threshold,
            direction="increasing" if change > 0 else "decreasing",
            status=status,
            evidence_ids=tuple(dict.fromkeys(item.evidence_id for item in evidence)),
            review_required=True,
            reasons=tuple(reasons),
        ))
    return tuple(results)


def assess_coaching_signals(
    signals: Iterable[CoachingSignal],
    *,
    now: datetime,
    max_evidence_age: timedelta = timedelta(days=30),
    conflicted_evidence_ids: Iterable[str] = (),
) -> tuple[CoachingAssessment, ...]:
    """Assess source freshness/conflicts without inferring coach intent as fact."""
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must be timezone-aware")
    if max_evidence_age.total_seconds() < 0:
        raise ValueError("max_evidence_age cannot be negative")
    now = now.astimezone(UTC)
    conflicted = set(conflicted_evidence_ids)
    results = []
    for signal in signals:
        latest = max(item.retrieved_at.astimezone(UTC) for item in signal.evidence)
        observed_times = [
            item.observed_at.astimezone(UTC)
            for item in signal.evidence
            if item.observed_at is not None
        ]
        missing_observation = any(item.observed_at is None for item in signal.evidence)
        stale = (
            now - signal.observed_at.astimezone(UTC) > max_evidence_age
            or any(now - observed_at > max_evidence_age for observed_at in observed_times)
        )
        future = (
            signal.observed_at.astimezone(UTC) > now
            or any(item.retrieved_at.astimezone(UTC) > now for item in signal.evidence)
            or any(observed_at > now for observed_at in observed_times)
        )
        conflict = any(item.evidence_id in conflicted for item in signal.evidence)
        unknown = any(item.status is EvidenceStatus.UNKNOWN for item in signal.evidence)
        reasons = []
        if stale:
            reasons.append("stale source-observed coaching evidence")
        if missing_observation:
            reasons.append("missing source-observation timestamp")
        if future:
            reasons.append("future-dated coaching evidence")
        if conflict:
            reasons.append("conflicting coaching evidence")
        if unknown:
            reasons.append("unknown coaching evidence")
        status = (
            EvidenceStatus.UNKNOWN
            if stale or missing_observation or future or conflict or unknown
            else EvidenceStatus.VERIFIED
            if any(item.status is EvidenceStatus.VERIFIED for item in signal.evidence)
            else EvidenceStatus.INFERRED
        )
        results.append(CoachingAssessment(
            signal_id=signal.signal_id,
            status=status,
            latest_retrieval_at=latest,
            review_required=True,
            reasons=tuple(reasons) or (
                "observed coaching change; usage impact remains a hypothesis",
            ),
        ))
    return tuple(results)
