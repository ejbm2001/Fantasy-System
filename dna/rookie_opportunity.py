"""Evidence-gated late-season rookie opportunity intelligence.

Only teams explicitly marked eliminated are activated. Rookie quality,
playing-time changes, coaching intent, and source provenance remain separate
signals; elimination alone never creates a projection or usage adjustment.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Iterable

from .models import EvidenceStatus
from .team_standings_feed import NFLTeamStanding


@dataclass(frozen=True)
class RookieProfile:
    player_id: str
    player_name: str
    team: str
    position: str
    rookie_season: int
    draft_pick: int | None
    pre_draft_grade: float | None
    source: str
    retrieved_at: datetime
    source_url: str | None = None

    def __post_init__(self) -> None:
        if not all((self.player_id.strip(), self.player_name.strip(),
                    self.team.strip(), self.position.strip(), self.source.strip())):
            raise ValueError("rookie identity, position, and source are required")
        if self.retrieved_at.tzinfo is None or self.retrieved_at.utcoffset() is None:
            raise ValueError("rookie profile retrieved_at must be timezone-aware")
        if self.draft_pick is not None and self.draft_pick < 1:
            raise ValueError("draft_pick must be positive")
        if self.pre_draft_grade is not None and not 0 <= self.pre_draft_grade <= 100:
            raise ValueError("pre_draft_grade must be between 0 and 100")


@dataclass(frozen=True)
class RookieUsageObservation:
    player_id: str
    team: str
    season: int
    week: int
    snap_share: float | None
    routes: float | None = None
    carries: float | None = None
    targets: float | None = None
    starts: int | None = None
    source: str = "unknown"
    observed_at: datetime | None = None
    retrieved_at: datetime | None = None
    source_url: str | None = None
    evidence_status: EvidenceStatus = EvidenceStatus.INFERRED

    def __post_init__(self) -> None:
        if not self.player_id.strip() or not self.team.strip() or not self.source.strip():
            raise ValueError("usage identity and source are required")
        for value in (self.observed_at, self.retrieved_at):
            if value is not None and (value.tzinfo is None or value.utcoffset() is None):
                raise ValueError("usage timestamps must be timezone-aware")
        if self.week < 1:
            raise ValueError("week must be positive")
        if self.snap_share is not None and not 0 <= self.snap_share <= 1:
            raise ValueError("snap_share must be a fraction from zero to one")
        for value in (self.routes, self.carries, self.targets, self.starts):
            if value is not None and value < 0:
                raise ValueError("usage counts cannot be negative")


@dataclass(frozen=True)
class RookieRoleSignal:
    player_id: str
    team: str
    kind: str
    statement: str
    source: str
    observed_at: datetime
    retrieved_at: datetime
    source_url: str | None = None
    evidence_status: EvidenceStatus = EvidenceStatus.INFERRED

    def __post_init__(self) -> None:
        if not all((self.player_id.strip(), self.team.strip(), self.kind.strip(),
                    self.statement.strip(), self.source.strip())):
            raise ValueError("role signal identity, kind, statement, and source are required")
        for value in (self.observed_at, self.retrieved_at):
            if value.tzinfo is None or value.utcoffset() is None:
                raise ValueError("role signal timestamps must be timezone-aware")


@dataclass(frozen=True)
class RookieOpportunityAssessment:
    player_id: str
    player_name: str
    team: str
    position: str
    rookie_season: int
    quality_basis: tuple[str, ...]
    team_eliminated: bool
    status: str
    role_trend: str
    snap_share_change: float | None
    routes_change: float | None
    carries_change: float | None
    targets_change: float | None
    supporting_signals: tuple[str, ...]
    evidence_sources: tuple[str, ...]
    evidence_urls: tuple[str, ...]
    latest_evidence_at: datetime | None
    confidence: str
    fantasy_use: str
    reason: str


def _delta(values: list[float | int | None]) -> float | None:
    known = [float(value) for value in values if value is not None]
    if len(known) < 2:
        return None
    return known[-1] - known[0]


def assess_eliminated_team_rookies(
    standings: Iterable[NFLTeamStanding],
    rookies: Iterable[RookieProfile],
    usage: Iterable[RookieUsageObservation],
    role_signals: Iterable[RookieRoleSignal] = (),
    *,
    season: int,
    minimum_grade: float = 80.0,
    maximum_draft_pick: int = 100,
    minimum_usage_observations: int = 2,
) -> tuple[RookieOpportunityAssessment, ...]:
    """Assess high-rated rookies on explicitly eliminated teams.

    Draft capital or a sourced pre-draft grade qualifies the rookie. Usage
    trends require chronological observations and are descriptive only.
    """
    if not 1999 <= season <= 2100:
        raise ValueError("season is outside supported range")
    if not 0 <= minimum_grade <= 100 or maximum_draft_pick < 1:
        raise ValueError("rookie qualification thresholds are invalid")
    if minimum_usage_observations < 2:
        raise ValueError("minimum_usage_observations must be at least two")

    team_status: dict[str, bool | None] = {}
    for item in standings:
        team = item.team.upper()
        if item.clinched is True and item.eliminated is True:
            team_status[team] = None
        else:
            team_status[team] = item.eliminated

    usage_by_player: dict[str, list[RookieUsageObservation]] = {}
    for item in usage:
        if item.season == season:
            usage_by_player.setdefault(item.player_id, []).append(item)
    signals_by_player: dict[str, list[RookieRoleSignal]] = {}
    for item in role_signals:
        signals_by_player.setdefault(item.player_id, []).append(item)

    output: list[RookieOpportunityAssessment] = []
    seen: set[str] = set()
    for rookie in rookies:
        if rookie.rookie_season != season or rookie.player_id in seen:
            continue
        seen.add(rookie.player_id)
        team = rookie.team.upper()
        eliminated = team_status.get(team)
        if eliminated is not True:
            continue
        quality: list[str] = []
        if rookie.pre_draft_grade is not None and rookie.pre_draft_grade >= minimum_grade:
            quality.append(f"pre_draft_grade>={minimum_grade:g}")
        if rookie.draft_pick is not None and rookie.draft_pick <= maximum_draft_pick:
            quality.append(f"draft_pick<={maximum_draft_pick}")
        if not quality:
            continue

        records = sorted(
            (item for item in usage_by_player.get(rookie.player_id, [])
             if item.team.upper() == team),
            key=lambda item: (item.week, item.observed_at or item.retrieved_at
                              or datetime.min.replace(tzinfo=timezone.utc)),
        )
        # Conflicting duplicate weeks are held rather than silently averaged.
        weeks = [item.week for item in records]
        if len(weeks) != len(set(weeks)):
            records = []
        signals = sorted(
            (item for item in signals_by_player.get(rookie.player_id, [])
             if item.team.upper() == team),
            key=lambda item: item.observed_at,
        )
        snap_change = _delta([item.snap_share for item in records])
        routes_change = _delta([item.routes for item in records])
        carries_change = _delta([item.carries for item in records])
        targets_change = _delta([item.targets for item in records])
        increasing = any(value is not None and value > 0 for value in
                         (snap_change, routes_change, carries_change, targets_change))
        has_usage = len(records) >= minimum_usage_observations
        signal_kinds = tuple(dict.fromkeys(item.kind for item in signals))
        if has_usage and increasing:
            role_trend = "increasing_observed_usage"
            status = "priority_watch"
            fantasy_use = "review for late-season waiver and lineup relevance"
        elif signal_kinds:
            role_trend = "coach_or_roster_signal_only"
            status = "monitor_for_confirmed_opportunity"
            fantasy_use = "watchlist only until usage confirms the role"
        elif has_usage:
            role_trend = "no_increase_observed"
            status = "development_watch"
            fantasy_use = "no automatic fantasy upgrade"
        else:
            role_trend = "insufficient_usage_evidence"
            status = "data_incomplete"
            fantasy_use = "no recommendation until usage coverage improves"

        sources = tuple(dict.fromkeys(
            [rookie.source] + [item.source for item in records] + [item.source for item in signals]
        ))
        urls = tuple(dict.fromkeys(
            [url for url in [rookie.source_url]
             + [item.source_url for item in records]
             + [item.source_url for item in signals] if url]
        ))
        timestamps = [rookie.retrieved_at] + [
            value for item in records for value in (item.observed_at, item.retrieved_at)
            if value is not None
        ] + [item.retrieved_at for item in signals]
        confidence = (
            "moderate" if has_usage and increasing and records
            and all(item.evidence_status is EvidenceStatus.VERIFIED for item in records)
            else "limited"
        )
        output.append(RookieOpportunityAssessment(
            player_id=rookie.player_id, player_name=rookie.player_name,
            team=team, position=rookie.position.upper(), rookie_season=season,
            quality_basis=tuple(quality), team_eliminated=True,
            status=status, role_trend=role_trend,
            snap_share_change=snap_change, routes_change=routes_change,
            carries_change=carries_change, targets_change=targets_change,
            supporting_signals=signal_kinds, evidence_sources=sources,
            evidence_urls=urls, latest_evidence_at=max(timestamps),
            confidence=confidence, fantasy_use=fantasy_use,
            reason=("Team is explicitly marked eliminated. " +
                    ("Observed role metrics increased across supplied appearances."
                     if has_usage and increasing else
                     "No confirmed increase in role metrics; signals remain watch-only.")),
        ))
    return tuple(sorted(output, key=lambda item: (item.team, item.player_name, item.player_id)))
