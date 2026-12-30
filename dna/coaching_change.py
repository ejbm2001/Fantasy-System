"""Coaching-change and organizational-shock intelligence.

Pure evaluation only: callers supply sourced observations. This module does not
fetch news, infer private locker-room sentiment, or assume a coaching change
creates a motivational boost. Positive and negative effects remain hypotheses
until supported by measured evidence.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Literal

Status = Literal["verified", "projected", "assumption", "unknown"]
Impact = Literal["positive", "negative", "neutral"]


@dataclass(frozen=True)
class CoachingSignal:
    category: str
    finding: str
    impact: Impact
    status: Status
    source: str | None = None
    observed_at: str | None = None
    confidence: float | None = None
    relevance: str | None = None

    def validate(self) -> None:
        if not self.category.strip() or not self.finding.strip():
            raise ValueError("Signal category and finding are required.")
        if self.impact not in ("positive", "negative", "neutral"):
            raise ValueError("Unsupported coaching signal impact.")
        if self.status not in ("verified", "projected", "assumption", "unknown"):
            raise ValueError("Unsupported coaching signal status.")
        if self.status == "verified" and not self.source:
            raise ValueError("Verified coaching signals must identify a source.")
        if self.confidence is not None and not 0 <= self.confidence <= 1:
            raise ValueError("Confidence must be between 0 and 1.")
        if self.observed_at:
            parsed = datetime.fromisoformat(self.observed_at.replace("Z", "+00:00"))
            if parsed.tzinfo is None:
                raise ValueError("observed_at must include a timezone.")


@dataclass(frozen=True)
class CoachingChangeAssessment:
    team: str
    event: str
    event_at: str
    signals: tuple[CoachingSignal, ...]
    comparison_window: str | None = None
    sample_size: int | None = None
    opponent_context: str | None = None
    market_context: str | None = None


REQUIRED_SIGNAL_CATEGORIES = (
    "leadership_change",
    "interim_staff_and_playcalling",
    "scheme_and_personnel_change",
    "player_usage_response",
    "team_performance_before_after",
    "opponent_preparation_and_matchup",
    "motivation_and_standings_context",
)


def build_coaching_change_report(assessment: CoachingChangeAssessment) -> dict:
    """Return an auditable report without converting speculation into fact."""
    if not assessment.team.strip() or not assessment.event.strip():
        raise ValueError("Team and coaching-change event are required.")
    event_time = datetime.fromisoformat(assessment.event_at.replace("Z", "+00:00"))
    if event_time.tzinfo is None:
        raise ValueError("event_at must include a timezone.")
    if assessment.sample_size is not None and assessment.sample_size < 0:
        raise ValueError("sample_size cannot be negative.")

    for signal in assessment.signals:
        signal.validate()

    by_category: dict[str, list[CoachingSignal]] = {}
    for signal in assessment.signals:
        by_category.setdefault(signal.category, []).append(signal)

    missing = [c for c in REQUIRED_SIGNAL_CATEGORIES if c not in by_category]
    positive = [asdict(s) for s in assessment.signals if s.impact == "positive"]
    negative = [asdict(s) for s in assessment.signals if s.impact == "negative"]
    neutral = [asdict(s) for s in assessment.signals if s.impact == "neutral"]
    unknown = [asdict(s) for s in assessment.signals if s.status == "unknown"]

    # A signal score is deliberately descriptive, not a win-probability model.
    # Only sourced verified observations contribute to the evidence balance.
    verified_positive = sum(s.impact == "positive" and s.status == "verified" for s in assessment.signals)
    verified_negative = sum(s.impact == "negative" and s.status == "verified" for s in assessment.signals)
    if verified_positive > verified_negative:
        evidence_balance = "more_verified_positive_than_negative_signals"
    elif verified_negative > verified_positive:
        evidence_balance = "more_verified_negative_than_positive_signals"
    elif verified_positive == verified_negative and verified_positive:
        evidence_balance = "verified_signals_are_balanced"
    else:
        evidence_balance = "insufficient_verified_directional_evidence"

    return {
        "team": assessment.team,
        "event": assessment.event,
        "event_at": assessment.event_at,
        "comparison_window": assessment.comparison_window,
        "sample_size": assessment.sample_size,
        "opponent_context": assessment.opponent_context,
        "market_context": assessment.market_context,
        "positive_signals": positive,
        "negative_signals": negative,
        "neutral_signals": neutral,
        "explicit_unknowns": unknown,
        "coverage": {
            "required_categories": list(REQUIRED_SIGNAL_CATEGORIES),
            "covered_categories": sorted(by_category),
            "missing_categories": missing,
        },
        "verified_evidence_balance": evidence_balance,
        "assessment_status": "ready_for_human_review" if not missing else "incomplete_evidence",
        "decision_guardrails": [
            "A coaching dismissal is not automatically positive or negative.",
            "Motivation and morale are hypotheses unless supported by observable evidence.",
            "Separate pre-change and post-change performance; disclose sample size and opponent quality.",
            "Do not infer causation from a small post-change sample.",
            "Evaluate interim staff, play-calling, scheme, personnel, player usage, injuries, opponent and standings.",
            "Use spreads, totals and market movement only as supplemental context, never as proof.",
            "Do not generate a win-probability adjustment from this evidence-balance label.",
            "Refresh after confirmed staff, depth-chart, injury or game-status updates.",
        ],
        "limitations": [
            "This module summarizes caller-supplied evidence and does not fetch or independently verify live news.",
            "The verified evidence balance is a count summary, not a predictive score or causal estimate.",
            "Live monitoring requires separately configured and tested data integrations.",
        ],
    }
