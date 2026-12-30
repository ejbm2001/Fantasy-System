"""Competitive urgency vs. injury preservation decision support.

This module adjusts a separately supplied, evidence-based baseline availability
estimate using team incentives. It is not a medical model and never overrides
an explicit medical non-clearance. Heuristic adjustments are capped and marked
uncalibrated until historical backtesting supports calibration.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class CompetitiveContext:
    must_win: bool | None = None
    division_swing: bool | None = None
    seeding_swing: bool | None = None
    elimination_risk: bool | None = None
    clinched_playoffs: bool | None = None
    seed_locked: bool | None = None
    next_opponent_importance: float | None = None


@dataclass(frozen=True)
class InjuryReadiness:
    baseline_play_probability: float | None = None
    medical_clearance: bool | None = None
    injury_severity: float | None = None
    practice_readiness: float | None = None
    contact_tolerance: float | None = None


@dataclass(frozen=True)
class CompetitiveUrgencyAssessment:
    competitive_urgency_score: float
    preservation_pressure_score: float
    probability_adjustment: float
    estimated_play_probability: float | None
    probability_label: str
    medical_gate: Literal["cleared", "not_cleared", "unknown"]
    evidence_completeness: float
    explanation: tuple[str, ...]
    limitations: tuple[str, ...]


def _unit_interval(value: float | None, field: str) -> float | None:
    if value is None:
        return None
    if not 0.0 <= value <= 1.0:
        raise ValueError(f"{field} must be between 0 and 1")
    return float(value)


def assess_competitive_urgency(
    context: CompetitiveContext,
    injury: InjuryReadiness,
) -> CompetitiveUrgencyAssessment:
    """Assess competitive incentives without treating them as medical evidence.

    The probability adjustment is deliberately capped at +/- 12 percentage
    points. It is only applied to a supplied baseline when medical clearance
    is explicitly true. Missing inputs remain unknown rather than being
    silently interpreted as false or zero.
    """
    if injury.baseline_play_probability is not None and not 0.0 <= injury.baseline_play_probability <= 1.0:
        raise ValueError("baseline_play_probability must be between 0 and 1")

    next_importance = _unit_interval(context.next_opponent_importance, "next_opponent_importance")
    severity = _unit_interval(injury.injury_severity, "injury_severity")
    _unit_interval(injury.practice_readiness, "practice_readiness")
    _unit_interval(injury.contact_tolerance, "contact_tolerance")

    urgency = 0.0
    known_urgency_weight = 0.0
    explanation: list[str] = []

    urgency_signals = (
        (context.must_win, 30.0, "Current game is a must-win."),
        (context.division_swing, 20.0, "Current result materially affects the division race."),
        (context.seeding_swing, 20.0, "Current result materially affects playoff seeding."),
        (context.elimination_risk, 15.0, "Current result carries elimination risk."),
    )
    for value, weight, message in urgency_signals:
        if value is not None:
            known_urgency_weight += weight
            if value:
                urgency += weight
                explanation.append(message)

    if next_importance is not None:
        known_urgency_weight += 15.0
        urgency += 15.0 * (1.0 - next_importance)
        if next_importance >= 0.7:
            explanation.append("The following opponent is important, increasing the incentive to preserve the player.")

    preservation = 0.0
    known_preservation_weight = 0.0
    if context.clinched_playoffs is not None:
        known_preservation_weight += 20.0
        if context.clinched_playoffs:
            preservation += 20.0
            explanation.append("Playoff qualification is clinched; competitive urgency may be reduced.")
    if context.seed_locked is not None:
        known_preservation_weight += 25.0
        if context.seed_locked:
            preservation += 25.0
            explanation.append("The team's seed is explicitly locked; preservation pressure increases.")
    if next_importance is not None:
        known_preservation_weight += 25.0
        preservation += 25.0 * next_importance
    if severity is not None:
        known_preservation_weight += 30.0
        preservation += 30.0 * severity
        if severity >= 0.7:
            explanation.append("High reported injury severity increases preservation pressure.")

    urgency_score = min(100.0, max(0.0, urgency))
    preservation_score = min(100.0, max(0.0, preservation))
    adjustment = max(-0.12, min(0.12, (urgency_score - preservation_score) / 100.0 * 0.12))

    medical_gate: Literal["cleared", "not_cleared", "unknown"]
    if injury.medical_clearance is True:
        medical_gate = "cleared"
    elif injury.medical_clearance is False:
        medical_gate = "not_cleared"
    else:
        medical_gate = "unknown"

    estimated_probability: float | None = None
    probability_label = "unavailable"
    if injury.baseline_play_probability is not None and medical_gate == "cleared":
        estimated_probability = min(1.0, max(0.0, injury.baseline_play_probability + adjustment))
        probability_label = "heuristic_adjustment_uncalibrated"
        explanation.append(
            "Availability estimate starts from the supplied baseline and applies a capped, uncalibrated competitive-context adjustment."
        )
    elif medical_gate == "not_cleared":
        explanation.append("Medical clearance is explicitly absent; competitive urgency cannot override this gate.")
    elif medical_gate == "unknown":
        explanation.append("Medical clearance is unknown; no adjusted play probability is emitted.")

    total_weight = 100.0
    known_weight = min(total_weight, known_urgency_weight) * 0.5 + min(total_weight, known_preservation_weight) * 0.5
    completeness = known_weight / total_weight

    limitations = (
        "Competitive incentives do not establish medical readiness or guarantee a coach will play the athlete.",
        "Practice participation and contact tolerance are retained as inputs for downstream medical/news analysis; this module does not diagnose injury or infer clearance.",
        "Probability adjustments are heuristic and uncalibrated; do not present them as validated odds until backtested against timestamped historical decisions.",
        "Unknown standings, clinch, seed, and game-importance fields remain unknown and must not be treated as negative signals.",
    )
    return CompetitiveUrgencyAssessment(
        competitive_urgency_score=round(urgency_score, 2),
        preservation_pressure_score=round(preservation_score, 2),
        probability_adjustment=round(adjustment, 4),
        estimated_play_probability=(
            round(estimated_probability, 4) if estimated_probability is not None else None
        ),
        probability_label=probability_label,
        medical_gate=medical_gate,
        evidence_completeness=round(completeness, 4),
        explanation=tuple(explanation),
        limitations=limitations,
    )
