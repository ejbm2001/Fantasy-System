"""Cross-module football context intelligence for D.N.A.

Evidence-in / auditable reports-out. This module does not fetch live feeds or
produce fantasy projections. Injury cascades, usage, game script, and divisional
patterns are evaluated as explicit evidence with uncertainty preserved.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Literal

ContextKind = Literal[
    "injury_domino",
    "player_usage",
    "game_script",
    "divisional_pattern",
]
SignalStatus = Literal["verified", "projected", "assumption", "unknown"]
SignalImpact = Literal["positive", "negative", "neutral"]

REQUIRED_CONTEXT_CATEGORIES: dict[str, tuple[str, ...]] = {
    "injury_domino": (
        "initiating_injury_and_status",
        "depth_chart_and_replacement",
        "affected_player_roles",
        "workload_and_snap_impact",
        "unit_and_teammate_cascade",
        "confirmation_and_timing",
    ),
    "player_usage": (
        "snap_and_route_share",
        "targets_carries_and_touch_share",
        "red_zone_and_high_value_usage",
        "role_trend_and_coaching_intent",
        "competition_and_personnel",
        "availability_and_health",
    ),
    "game_script": (
        "team_strength_and_efficiency",
        "opponent_strength_and_matchup",
        "spread_and_game_total_context",
        "pace_and_play_call_tendencies",
        "lead_trail_and_neutral_scenarios",
        "personnel_and_injury_context",
    ),
    "divisional_pattern": (
        "historical_divisional_performance",
        "sweep_and_regression_context",
        "home_away_split",
        "rivalry_familiarity",
        "current_roster_and_injuries",
        "standings_and_playoff_context",
    ),
}


@dataclass(frozen=True)
class ContextSignal:
    category: str
    finding: str
    impact: SignalImpact
    status: SignalStatus
    source: str | None = None
    observed_at: str | None = None
    confidence: float | None = None
    relevance: str | None = None

    def validate(self) -> None:
        if not self.category.strip() or not self.finding.strip():
            raise ValueError("Context signal category and finding are required.")
        if self.impact not in ("positive", "negative", "neutral"):
            raise ValueError("Unsupported context signal impact.")
        if self.status not in ("verified", "projected", "assumption", "unknown"):
            raise ValueError("Unsupported context signal status.")
        if self.status == "verified" and not self.source:
            raise ValueError("Verified context signals must identify a source.")
        if self.confidence is not None and not 0 <= self.confidence <= 1:
            raise ValueError("Confidence must be between 0 and 1.")
        if self.observed_at:
            parsed = datetime.fromisoformat(self.observed_at.replace("Z", "+00:00"))
            if parsed.tzinfo is None:
                raise ValueError("observed_at must include a timezone.")


@dataclass(frozen=True)
class FootballContextAssessment:
    kind: ContextKind
    subject: str
    event: str
    event_at: str
    signals: tuple[ContextSignal, ...]
    impacted_entities: tuple[str, ...] = ()
    comparison_window: str | None = None
    sample_size: int | None = None
    market_context: str | None = None


def build_context_report(assessment: FootballContextAssessment) -> dict:
    """Build one context report; missing categories remain a readiness blocker."""
    if assessment.kind not in REQUIRED_CONTEXT_CATEGORIES:
        raise ValueError("Unsupported football context assessment kind.")
    if not assessment.subject.strip() or not assessment.event.strip():
        raise ValueError("Context subject and event are required.")
    event_time = datetime.fromisoformat(assessment.event_at.replace("Z", "+00:00"))
    if event_time.tzinfo is None:
        raise ValueError("event_at must include a timezone.")
    if assessment.sample_size is not None and assessment.sample_size < 0:
        raise ValueError("sample_size cannot be negative.")

    for signal in assessment.signals:
        signal.validate()

    by_category: dict[str, list[ContextSignal]] = {}
    for signal in assessment.signals:
        by_category.setdefault(signal.category, []).append(signal)

    required = REQUIRED_CONTEXT_CATEGORIES[assessment.kind]
    missing = [category for category in required if category not in by_category]
    positive = [asdict(s) for s in assessment.signals if s.impact == "positive"]
    negative = [asdict(s) for s in assessment.signals if s.impact == "negative"]
    neutral = [asdict(s) for s in assessment.signals if s.impact == "neutral"]
    unknown = [asdict(s) for s in assessment.signals if s.status == "unknown"]

    return {
        "kind": assessment.kind,
        "subject": assessment.subject,
        "event": assessment.event,
        "event_at": assessment.event_at,
        "comparison_window": assessment.comparison_window,
        "sample_size": assessment.sample_size,
        "impacted_entities": list(assessment.impacted_entities),
        "market_context": assessment.market_context,
        "positive_signals": positive,
        "negative_signals": negative,
        "neutral_signals": neutral,
        "explicit_unknowns": unknown,
        "coverage": {
            "required_categories": list(required),
            "covered_categories": sorted(by_category),
            "missing_categories": missing,
        },
        "assessment_status": "ready_for_human_review" if not missing else "incomplete_evidence",
        "guardrails": [
            "Verified observations require a named source; preserve timezone-aware timestamps.",
            "Projections and assumptions are not confirmed facts; unknowns remain visible.",
            "Do not infer causation from a small sample or a single game.",
            "Injury impact must be traced through depth chart, role, workload, and affected teammates.",
            "Usage analysis distinguishes snaps, routes, targets, carries, high-value touches, and role trend.",
            "Game-script analysis uses spread and total as context, not as certainty; test lead, trail, and neutral scenarios.",
            "Divisional sweeps are possible; historical rarity is not proof that regression or a loss is due.",
            "Market data is supplemental and cannot override confirmed availability or league truth.",
            "This report does not create a fantasy projection or win-probability adjustment.",
        ],
        "limitations": [
            "Caller-supplied evidence only; no live news, play-by-play, injury, depth-chart, or market feeds are fetched.",
            "Assessment readiness means evidence coverage is present, not that the evidence proves a causal effect.",
        ],
    }
