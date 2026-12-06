"""Evidence-first explanation layer for D.N.A. fantasy decisions.

This module does not fetch live NFL, weather, league, or waiver data and does not
invent projections. Callers supply timestamped evidence from authorized sources.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Iterable, Literal

EvidenceStatus = Literal["verified", "projected", "assumption", "unknown"]
Impact = Literal["advantage", "disadvantage", "neutral"]


@dataclass(frozen=True)
class Evidence:
    category: str
    finding: str
    impact: Impact
    status: EvidenceStatus
    source: str | None = None
    observed_at: str | None = None
    confidence: float | None = None
    relevance: str | None = None

    def validate(self) -> None:
        if not self.category.strip() or not self.finding.strip():
            raise ValueError("Evidence category and finding are required.")
        if self.status == "verified" and not self.source:
            raise ValueError("Verified evidence must identify its source.")
        if self.confidence is not None and not 0 <= self.confidence <= 1:
            raise ValueError("Confidence must be between 0 and 1.")
        if self.observed_at:
            # Require parseable, timezone-aware timestamps to avoid ambiguous freshness.
            parsed = datetime.fromisoformat(self.observed_at.replace("Z", "+00:00"))
            if parsed.tzinfo is None:
                raise ValueError("observed_at must include a timezone.")


@dataclass(frozen=True)
class Alternative:
    label: str
    summary: str
    evidence: tuple[Evidence, ...] = ()


@dataclass(frozen=True)
class Recommendation:
    player: str
    action: str
    rationale: str
    evidence: tuple[Evidence, ...]
    alternatives: tuple[Alternative, ...] = ()
    league_position: str | None = None
    weather_relevant: bool = True
    waiver_candidates_reviewed: bool = False
    waiver_activity_reviewed: bool = False


REQUIRED_CATEGORIES = (
    "player_usage",
    "opponent_defense",
    "offense_availability",
    "defense_availability",
    "league_context",
    "waiver_wire",
)
WEATHER_CATEGORY = "weather"


def build_decision_report(recommendation: Recommendation) -> dict:
    """Build an auditable pros/cons report and disclose missing evidence.

    Unknowns count as coverage only when explicitly recorded as unknown. A missing
    category remains missing and prevents a report from being marked ready.
    """
    if not recommendation.player.strip() or not recommendation.action.strip():
        raise ValueError("Player and action are required.")

    for item in recommendation.evidence:
        item.validate()
    for alternative in recommendation.alternatives:
        for item in alternative.evidence:
            item.validate()

    by_category: dict[str, list[Evidence]] = {}
    for item in recommendation.evidence:
        by_category.setdefault(item.category, []).append(item)

    required = list(REQUIRED_CATEGORIES)
    if recommendation.weather_relevant:
        required.append(WEATHER_CATEGORY)

    missing = [category for category in required if category not in by_category]
    advantages = [asdict(x) for x in recommendation.evidence if x.impact == "advantage"]
    disadvantages = [asdict(x) for x in recommendation.evidence if x.impact == "disadvantage"]
    neutral = [asdict(x) for x in recommendation.evidence if x.impact == "neutral"]
    unknowns = [
        asdict(x) for x in recommendation.evidence
        if x.status == "unknown" or x.impact == "neutral"
    ]

    verified_count = sum(x.status == "verified" for x in recommendation.evidence)
    projected_count = sum(x.status == "projected" for x in recommendation.evidence)
    assumption_count = sum(x.status == "assumption" for x in recommendation.evidence)
    unknown_count = sum(x.status == "unknown" for x in recommendation.evidence)

    return {
        "player": recommendation.player,
        "action": recommendation.action,
        "why": recommendation.rationale,
        "league_position": recommendation.league_position,
        "advantages": advantages,
        "disadvantages_and_risks": disadvantages,
        "neutral_context_and_unknowns": neutral,
        "explicit_unknowns": unknowns,
        "alternatives": [
            {
                "label": alt.label,
                "summary": alt.summary,
                "evidence": [asdict(x) for x in alt.evidence],
            }
            for alt in recommendation.alternatives
        ],
        "evidence_summary": {
            "verified": verified_count,
            "projected": projected_count,
            "assumptions": assumption_count,
            "unknown": unknown_count,
        },
        "coverage": {
            "required_categories": required,
            "covered_categories": sorted(by_category),
            "missing_categories": missing,
            "waiver_candidates_reviewed": recommendation.waiver_candidates_reviewed,
            "waiver_activity_reviewed": recommendation.waiver_activity_reviewed,
        },
        "decision_status": "ready_for_human_review" if not missing else "incomplete_evidence",
        "limitations": [
            "This report summarizes supplied evidence; it does not independently verify source truth.",
            "Live data access and refresh must be provided by configured data integrations.",
            "Projections and assumptions are not facts; check status and timestamps before acting.",
        ],
    }
