"""Evidence-gated integration of injury, coaching, standings and workload context.

This is decision support, not a medical model. It never infers medical clearance
from comments, standings, or practice participation.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Literal

from .competitive_urgency import (
    CompetitiveContext, InjuryReadiness, CompetitiveUrgencyAssessment,
    assess_competitive_urgency,
)
from .models import EvidenceRecord, EvidenceStatus
from .team_standings_feed import NFLTeamStanding


@dataclass(frozen=True)
class WorkloadReadiness:
    """Separately sourced expected workload fraction, not an active/inactive flag."""
    expected_workload_fraction: float | None = None
    source_label: str | None = None


@dataclass(frozen=True)
class InjuryDecisionInput:
    player_name: str
    team: str
    injury_evidence: tuple[EvidenceRecord, ...]
    coaching_evidence: tuple[EvidenceRecord, ...]
    baseline_play_probability: float | None
    medical_clearance: bool | None
    injury_severity: float | None = None
    practice_readiness: float | None = None
    contact_tolerance: float | None = None
    workload: WorkloadReadiness = WorkloadReadiness()
    competitive_context: CompetitiveContext = CompetitiveContext()
    conflicted_evidence_ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class InjuryDecisionAssessment:
    player_name: str
    team: str
    availability: CompetitiveUrgencyAssessment
    workload_fraction: float | None
    workload_label: Literal["unknown", "limited", "managed", "normal"]
    injury_evidence_status: EvidenceStatus
    coaching_evidence_status: EvidenceStatus
    standings_age_hours: float
    evidence_gate: Literal["pass", "hold"]
    reasons: tuple[str, ...]
    source_evidence_ids: tuple[str, ...]
    limitations: tuple[str, ...]


def _freshness_status(
    evidence: tuple[EvidenceRecord, ...],
    *,
    now: datetime,
    max_age: timedelta,
    conflicted_ids: frozenset[str] = frozenset(),
) -> tuple[EvidenceStatus, list[str]]:
    if not evidence:
        return EvidenceStatus.UNKNOWN, ["required evidence is missing"]
    reasons: list[str] = []
    statuses = {item.status for item in evidence}
    if any(item.evidence_id in conflicted_ids for item in evidence):
        reasons.append("one or more evidence records conflict with another source")
    if EvidenceStatus.UNKNOWN in statuses:
        reasons.append("one or more evidence records are explicitly unknown")
    stale = any(
        now - item.retrieved_at.astimezone(timezone.utc) > max_age
        for item in evidence
    )
    future = any(
        item.retrieved_at.astimezone(timezone.utc) > now
        for item in evidence
    )
    if stale:
        reasons.append("one or more evidence records are stale")
    if future:
        reasons.append("one or more evidence records are future-dated")
    if reasons:
        return EvidenceStatus.UNKNOWN, reasons
    if EvidenceStatus.VERIFIED in statuses:
        return EvidenceStatus.VERIFIED, []
    return EvidenceStatus.INFERRED, []


def assess_injury_decision(
    item: InjuryDecisionInput,
    standing: NFLTeamStanding,
    *,
    now: datetime,
    max_evidence_age: timedelta = timedelta(hours=36),
    max_standings_age: timedelta = timedelta(hours=24),
) -> InjuryDecisionAssessment:
    """Join current injury/coaching evidence with standings and a separate workload input.

    A probability is withheld unless injury, coaching, and standings evidence
    pass freshness checks and medical clearance is explicitly true. Competitive
    context modifies an independently supplied baseline by a capped heuristic.
    """
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must be timezone-aware")
    if max_evidence_age.total_seconds() < 0 or max_standings_age.total_seconds() < 0:
        raise ValueError("freshness windows cannot be negative")
    if not item.player_name.strip() or not item.team.strip():
        raise ValueError("player_name and team are required")
    now = now.astimezone(timezone.utc)

    conflicted_ids = frozenset(item.conflicted_evidence_ids)
    injury_status, injury_reasons = _freshness_status(
        item.injury_evidence, now=now, max_age=max_evidence_age,
        conflicted_ids=conflicted_ids,
    )
    coaching_status, coaching_reasons = _freshness_status(
        item.coaching_evidence, now=now, max_age=max_evidence_age,
        conflicted_ids=conflicted_ids,
    )
    reasons = [f"injury evidence: {reason}" for reason in injury_reasons]
    reasons.extend(f"coaching evidence: {reason}" for reason in coaching_reasons)
    for source_name, records in (("injury", item.injury_evidence), ("coaching", item.coaching_evidence)):
        for record in records:
            statement = record.statement.casefold()
            if item.player_name.casefold() not in statement or item.team.casefold() not in statement:
                reasons.append(f"{source_name} evidence identity does not explicitly match player and team")
                if source_name == "injury":
                    injury_status = EvidenceStatus.UNKNOWN
                else:
                    coaching_status = EvidenceStatus.UNKNOWN

    if standing.team.casefold() != item.team.casefold():
        reasons.append("standings team does not match player team")
        standings_age = float("inf")
        standings_fresh = False
    else:
        standings_age = max(
            0.0,
            (now - standing.retrieved_at.astimezone(timezone.utc)).total_seconds() / 3600,
        )
        standings_fresh = (
            standing.retrieved_at.astimezone(timezone.utc) <= now
            and standings_age <= max_standings_age.total_seconds() / 3600
            and standing.evidence.status is not EvidenceStatus.UNKNOWN
        )
        if not standings_fresh:
            reasons.append("standings evidence is stale, unknown, or future-dated")

    # Standings only supply explicit clinch status. A seed is not considered
    # locked merely because a team currently occupies a particular seed.
    context = CompetitiveContext(
        must_win=item.competitive_context.must_win,
        division_swing=item.competitive_context.division_swing,
        seeding_swing=item.competitive_context.seeding_swing,
        elimination_risk=item.competitive_context.elimination_risk,
        clinched_playoffs=standing.clinched,
        seed_locked=item.competitive_context.seed_locked,
        next_opponent_importance=item.competitive_context.next_opponent_importance,
    )

    all_evidence_pass = (
        injury_status is not EvidenceStatus.UNKNOWN
        and coaching_status is not EvidenceStatus.UNKNOWN
        and standings_fresh
    )
    readiness = InjuryReadiness(
        baseline_play_probability=item.baseline_play_probability,
        medical_clearance=item.medical_clearance,
        injury_severity=item.injury_severity,
        practice_readiness=item.practice_readiness,
        contact_tolerance=item.contact_tolerance,
    )
    availability = assess_competitive_urgency(context, readiness)

    # Even if the standalone modifier has enough inputs, this integrated
    # assessment withholds the estimate when required upstream evidence fails.
    if not all_evidence_pass and availability.estimated_play_probability is not None:
        availability = CompetitiveUrgencyAssessment(
            competitive_urgency_score=availability.competitive_urgency_score,
            preservation_pressure_score=availability.preservation_pressure_score,
            probability_adjustment=availability.probability_adjustment,
            estimated_play_probability=None,
            probability_label="held_missing_or_stale_evidence",
            medical_gate=availability.medical_gate,
            evidence_completeness=availability.evidence_completeness,
            explanation=availability.explanation + ("Integrated evidence gate failed; probability withheld.",),
            limitations=availability.limitations,
        )

    fraction = item.workload.expected_workload_fraction
    if fraction is not None and not 0.0 <= fraction <= 1.0:
        raise ValueError("expected_workload_fraction must be between 0 and 1")
    if fraction is None:
        workload_label: Literal["unknown", "limited", "managed", "normal"] = "unknown"
    elif fraction < 0.50:
        workload_label = "limited"
    elif fraction < 0.80:
        workload_label = "managed"
    else:
        workload_label = "normal"

    source_ids = tuple(dict.fromkeys(
        [record.evidence_id for record in item.injury_evidence]
        + [record.evidence_id for record in item.coaching_evidence]
        + [standing.evidence.evidence_id]
    ))
    limitations = (
        "Workload fraction is a separately supplied estimate; it is not derived from an active designation.",
        "Coaching comments are retained as evidence but are not interpreted as medical clearance.",
        "The competitive adjustment is heuristic and uncalibrated pending timestamped historical backtesting.",
        "No fantasy start/sit recommendation is produced by this module alone.",
    )
    return InjuryDecisionAssessment(
        player_name=item.player_name,
        team=item.team,
        availability=availability,
        workload_fraction=fraction,
        workload_label=workload_label,
        injury_evidence_status=injury_status,
        coaching_evidence_status=coaching_status,
        standings_age_hours=round(standings_age, 2) if standings_fresh else standings_age,
        evidence_gate="pass" if all_evidence_pass else "hold",
        reasons=tuple(reasons),
        source_evidence_ids=source_ids,
        limitations=limitations,
    )
