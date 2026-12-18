"""Point-in-time NFL team storyline intelligence for preseason evaluation.

This module freezes only evidence available by a declared preseason cutoff.
It reports evidence coverage and verified signal balance; it does not assign
unvalidated dominance scores, probabilities, or team rankings.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Literal

SignalStatus = Literal["verified", "projected", "assumption", "unknown"]
SignalImpact = Literal["positive", "negative", "neutral"]

TEAM_STORYLINE_CATEGORIES = (
    "quarterback_stability_and_development",
    "coaching_and_scheme_continuity",
    "offensive_line_quality_and_depth",
    "skill_position_roles_and_competition",
    "defensive_roster_and_coordinator",
    "roster_additions_departures_and_continuity",
    "injury_and_availability",
    "schedule_rest_and_travel",
    "team_performance_trend_and_efficiency",
    "market_implied_expectations",
)


def _parse_timestamp(value: str, field: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (AttributeError, ValueError) as exc:
        raise ValueError(f"{field} must be a valid ISO-8601 timestamp.") from exc
    if parsed.tzinfo is None:
        raise ValueError(f"{field} must include a timezone.")
    return parsed


@dataclass(frozen=True)
class TeamStorylineSignal:
    category: str
    finding: str
    impact: SignalImpact
    status: SignalStatus
    source: str | None = None
    observed_at: str | None = None
    available_at: str | None = None
    confidence: float | None = None
    relevance: str | None = None

    def validate(self, *, cutoff: datetime) -> None:
        if not self.category.strip() or not self.finding.strip():
            raise ValueError("Storyline category and finding are required.")
        if self.impact not in ("positive", "negative", "neutral"):
            raise ValueError("Unsupported storyline impact.")
        if self.status not in ("verified", "projected", "assumption", "unknown"):
            raise ValueError("Unsupported storyline evidence status.")
        if self.status == "verified" and not self.source:
            raise ValueError("Verified storyline evidence must identify its source.")
        if self.confidence is not None and not 0 <= self.confidence <= 1:
            raise ValueError("Storyline confidence must be between 0 and 1.")
        if self.status == "unknown":
            if self.observed_at or self.available_at:
                if not self.observed_at or not self.available_at:
                    raise ValueError("Unknown signal timestamps must be supplied together.")
        else:
            if not self.observed_at or not self.available_at:
                raise ValueError("Non-unknown signals require observed_at and available_at.")
        if self.observed_at:
            observed = _parse_timestamp(self.observed_at, "observed_at")
            if observed > cutoff:
                raise ValueError("Storyline observation occurs after the preseason cutoff.")
        if self.available_at:
            available = _parse_timestamp(self.available_at, "available_at")
            if available > cutoff:
                raise ValueError("Storyline evidence was not available by the preseason cutoff.")
            if self.observed_at and available < _parse_timestamp(self.observed_at, "observed_at"):
                raise ValueError("Evidence cannot be available before it was observed.")


@dataclass(frozen=True)
class TeamStorylineAssessment:
    team_id: str
    team_name: str
    season: int
    preseason_cutoff: str
    signals: tuple[TeamStorylineSignal, ...]


def build_team_storyline_report(assessment: TeamStorylineAssessment) -> dict:
    """Build an auditable preseason team report without hindsight leakage."""
    if not assessment.team_id.strip() or not assessment.team_name.strip():
        raise ValueError("Canonical team ID and team name are required.")
    if assessment.season < 2000:
        raise ValueError("Season is outside supported bounds.")
    cutoff = _parse_timestamp(assessment.preseason_cutoff, "preseason_cutoff")
    for signal in assessment.signals:
        signal.validate(cutoff=cutoff)

    by_category: dict[str, list[TeamStorylineSignal]] = {}
    for signal in assessment.signals:
        by_category.setdefault(signal.category, []).append(signal)

    missing = [category for category in TEAM_STORYLINE_CATEGORIES if category not in by_category]
    verified_positive = sum(
        signal.status == "verified" and signal.impact == "positive"
        for signal in assessment.signals
    )
    verified_negative = sum(
        signal.status == "verified" and signal.impact == "negative"
        for signal in assessment.signals
    )
    if verified_positive > verified_negative:
        balance = "more_verified_positive_than_negative_signals"
    elif verified_negative > verified_positive:
        balance = "more_verified_negative_than_positive_signals"
    elif verified_positive:
        balance = "verified_directional_signals_are_balanced"
    else:
        balance = "insufficient_verified_directional_evidence"

    return {
        "team_id": assessment.team_id,
        "team_name": assessment.team_name,
        "season": assessment.season,
        "preseason_cutoff": assessment.preseason_cutoff,
        "signals": [asdict(signal) for signal in assessment.signals],
        "coverage": {
            "required_categories": list(TEAM_STORYLINE_CATEGORIES),
            "covered_categories": sorted(by_category),
            "missing_categories": missing,
        },
        "verified_signal_balance": balance,
        "verified_positive_signal_count": verified_positive,
        "verified_negative_signal_count": verified_negative,
        "assessment_status": "ready_for_human_review" if not missing else "incomplete_evidence",
        "dominance_forecast_status": "not_calibrated",
        "guardrails": [
            "Only evidence available by the declared preseason cutoff may enter this assessment.",
            "Observed time and first-known/available time are distinct and both are retained.",
            "Projected, assumed and unknown evidence never counts as a verified fact.",
            "A positive storyline is not proof of future wins; a negative storyline is not proof of failure.",
            "Market expectations are context, not independent proof of team quality.",
            "Do not infer causation from roster headlines or small performance samples.",
            "This report does not generate win probabilities, dominance rankings, or fantasy projections.",
        ],
        "limitations": [
            "Evidence is supplied by authorized callers; this module does not fetch or independently verify news.",
            "A calibrated team-strength model and verified season outcomes are required before ranking teams.",
        ],
    }


def build_team_storyline_cohort_report(
    assessments: tuple[TeamStorylineAssessment, ...],
    *,
    expected_season: int,
    preseason_cutoff: str,
) -> dict:
    """Validate a full 32-team preseason evidence cohort; never rank uncalibrated teams."""
    cutoff = _parse_timestamp(preseason_cutoff, "preseason_cutoff")
    if expected_season < 2000:
        raise ValueError("Season is outside supported bounds.")
    reports = [build_team_storyline_report(item) for item in assessments]
    if any(item.season != expected_season for item in assessments):
        raise ValueError("All team assessments must use the expected season.")
    if any(_parse_timestamp(item.preseason_cutoff, "preseason_cutoff") != cutoff
           for item in assessments):
        raise ValueError("All teams must share the same preseason cutoff.")
    team_ids = [item.team_id for item in assessments]
    if len(team_ids) != len(set(team_ids)):
        raise ValueError("Team IDs must be unique within a cohort.")
    if len(team_ids) > 32:
        raise ValueError("A cohort cannot contain more than 32 NFL teams.")

    incomplete_teams = [
        report["team_id"] for report in reports
        if report["assessment_status"] != "ready_for_human_review"
    ]
    full_cohort = len(reports) == 32
    return {
        "season": expected_season,
        "preseason_cutoff": preseason_cutoff,
        "team_count": len(reports),
        "expected_team_count": 32,
        "missing_team_count": 32 - len(reports),
        "incomplete_team_ids": incomplete_teams,
        "teams": reports,
        "cohort_status": (
            "ready_for_human_review"
            if full_cohort and not incomplete_teams
            else "incomplete_32_team_cohort"
        ),
        "dominance_ranking_status": "not_calibrated",
        "guardrails": [
            "No team is ranked from raw storyline counts or subjective narrative strength.",
            "A complete cohort requires 32 unique canonical NFL team IDs.",
            "Compare preseason assessments only with outcomes recorded after the forecast cutoff.",
            "Do not backfill preseason inputs with information learned during the season.",
        ],
    }
