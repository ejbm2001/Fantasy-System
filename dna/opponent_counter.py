"""Opponent defensive adjustment and offensive counter-response intelligence.

Consumes sourced, timestamped observations. It never assumes a defense will
react in a particular way merely because an offensive player is unavailable.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Literal

ResponseType = Literal[
    "box_count", "run_front", "blitz_rate", "pressure_package",
    "coverage_shell", "bracket_or_double", "man_zone_mix",
    "spy_or_contain", "personnel_package", "other",
]
Effect = Literal["advantage", "disadvantage", "neutral", "unknown"]
EvidenceStatus = Literal["verified", "projected", "assumption", "unknown"]


def _time(value: str, field: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError(f"{field} must include a timezone.")
    return parsed


@dataclass(frozen=True)
class DefensiveAdjustment:
    adjustment_id: str
    game_id: str
    offense_team_id: str
    defense_team_id: str
    trigger_event_id: str
    trigger_description: str
    response_type: ResponseType
    response_description: str
    effect_on_offense: Effect
    status: EvidenceStatus
    source: str
    observed_at: str
    retrieved_at: str
    affected_entity_ids: tuple[str, ...] = ()
    comparison_window: str | None = None
    sample_size: int | None = None
    confidence: float | None = None
    caveat: str | None = None

    def validate(self, as_of: str) -> None:
        required = (
            self.adjustment_id, self.game_id, self.offense_team_id,
            self.defense_team_id, self.trigger_event_id, self.trigger_description,
            self.response_description, self.source,
        )
        if any(not value.strip() for value in required):
            raise ValueError("Adjustment identity, teams, trigger, response and source are required.")
        if self.offense_team_id == self.defense_team_id:
            raise ValueError("Offense and defense team IDs must differ.")
        if self.response_type not in (
            "box_count", "run_front", "blitz_rate", "pressure_package",
            "coverage_shell", "bracket_or_double", "man_zone_mix",
            "spy_or_contain", "personnel_package", "other",
        ):
            raise ValueError("Unsupported defensive response type.")
        if self.effect_on_offense not in ("advantage", "disadvantage", "neutral", "unknown"):
            raise ValueError("Unsupported effect on offense.")
        if self.status not in ("verified", "projected", "assumption", "unknown"):
            raise ValueError("Unsupported evidence status.")
        observed = _time(self.observed_at, "observed_at")
        retrieved = _time(self.retrieved_at, "retrieved_at")
        cutoff = _time(as_of, "as_of")
        if retrieved < observed:
            raise ValueError("retrieved_at cannot precede observed_at.")
        if retrieved > cutoff:
            raise ValueError("Adjustment was retrieved after the report cutoff.")
        if self.sample_size is not None and self.sample_size < 0:
            raise ValueError("sample_size cannot be negative.")
        if self.confidence is not None and not 0 <= self.confidence <= 1:
            raise ValueError("confidence must be between 0 and 1.")
        if self.status == "verified" and not self.source.strip():
            raise ValueError("Verified adjustments require a source.")


@dataclass(frozen=True)
class OffensiveCounter:
    counter_id: str
    adjustment_id: str
    game_id: str
    offense_team_id: str
    countermeasure: str
    mechanism: str
    effect_on_offense: Effect
    status: EvidenceStatus
    source: str
    observed_at: str
    retrieved_at: str
    affected_entity_ids: tuple[str, ...] = ()
    sample_size: int | None = None
    confidence: float | None = None
    caveat: str | None = None

    def validate(self, as_of: str) -> None:
        required = (
            self.counter_id, self.adjustment_id, self.game_id,
            self.offense_team_id, self.countermeasure, self.mechanism, self.source,
        )
        if any(not value.strip() for value in required):
            raise ValueError("Countermeasure identity, game, offense, mechanism and source are required.")
        if self.effect_on_offense not in ("advantage", "disadvantage", "neutral", "unknown"):
            raise ValueError("Unsupported countermeasure effect.")
        if self.status not in ("verified", "projected", "assumption", "unknown"):
            raise ValueError("Unsupported evidence status.")
        observed = _time(self.observed_at, "observed_at")
        retrieved = _time(self.retrieved_at, "retrieved_at")
        cutoff = _time(as_of, "as_of")
        if retrieved < observed:
            raise ValueError("retrieved_at cannot precede observed_at.")
        if retrieved > cutoff:
            raise ValueError("Countermeasure was retrieved after the report cutoff.")
        if self.sample_size is not None and self.sample_size < 0:
            raise ValueError("sample_size cannot be negative.")
        if self.confidence is not None and not 0 <= self.confidence <= 1:
            raise ValueError("confidence must be between 0 and 1.")
        if self.status == "verified" and not self.source.strip():
            raise ValueError("Verified countermeasures require a source.")


def build_opponent_counter_report(
    adjustments: tuple[DefensiveAdjustment, ...],
    counters: tuple[OffensiveCounter, ...],
    *,
    as_of: str,
) -> dict:
    """Link observed defensive responses to sourced offensive countermeasures."""
    cutoff = _time(as_of, "as_of")
    adjustment_ids: dict[str, DefensiveAdjustment] = {}
    eligible_adjustments = []
    for item in adjustments:
        item.validate(as_of)
        if item.adjustment_id in adjustment_ids:
            raise ValueError("Duplicate defensive adjustment ID.")
        adjustment_ids[item.adjustment_id] = item
        if _time(item.retrieved_at, "retrieved_at") <= cutoff:
            eligible_adjustments.append(item)

    counter_ids: set[str] = set()
    linked_counters: dict[str, list[OffensiveCounter]] = {}
    orphan_counters = []
    for item in counters:
        item.validate(as_of)
        if item.counter_id in counter_ids:
            raise ValueError("Duplicate offensive counter ID.")
        counter_ids.add(item.counter_id)
        adjustment = adjustment_ids.get(item.adjustment_id)
        if adjustment is None:
            orphan_counters.append(item.counter_id)
            continue
        if (item.game_id != adjustment.game_id
                or item.offense_team_id != adjustment.offense_team_id):
            raise ValueError("Countermeasure game/offense identity does not match adjustment.")
        if _time(item.observed_at, "counter observed_at") < _time(
            adjustment.observed_at, "adjustment observed_at"
        ):
            raise ValueError("Offensive countermeasure cannot precede the defensive adjustment.")
        if _time(item.retrieved_at, "retrieved_at") <= cutoff:
            linked_counters.setdefault(item.adjustment_id, []).append(item)

    chains = []
    unresolved = []
    for adjustment in eligible_adjustments:
        linked = linked_counters.get(adjustment.adjustment_id, [])
        chain = {
            "defensive_adjustment": asdict(adjustment),
            "offensive_countermeasures": [asdict(item) for item in linked],
            "chain_status": (
                "verified_countermeasure_observed"
                if any(item.status == "verified" for item in linked)
                else ("unverified_countermeasure_recorded" if linked else "countermeasure_unknown")
            ),
            "review_questions": [
                "Did the defensive response persist across a meaningful sample?",
                "Did the response change player routes, targets, carries, pressure or high-value touches?",
                "Did the offense successfully counter it, and was that response repeatable?",
                "Did personnel, score, down-and-distance or opponent quality explain the change?",
                "Does the upcoming opponent use a comparable scheme and personnel?",
            ],
        }
        chains.append(chain)
        if not any(item.status == "verified" for item in linked):
            unresolved.append(adjustment.adjustment_id)

    covered = len(eligible_adjustments) - len(unresolved)
    return {
        "as_of": as_of,
        "defensive_adjustments_reviewed": len(eligible_adjustments),
        "offensive_countermeasures_reviewed": sum(
            len(chain["offensive_countermeasures"]) for chain in chains
        ),
        "adjustment_chains": chains,
        "unresolved_adjustments": unresolved,
        "orphan_countermeasure_ids": orphan_counters,
        "coverage": {
            "adjustments_with_verified_countermeasure": covered,
            "adjustments_without_observed_countermeasure": len(unresolved),
            "countermeasure_coverage": (
                round(covered / len(eligible_adjustments), 3)
                if eligible_adjustments else 0.0
            ),
        },
        "assessment_status": (
            "ready_for_human_review"
            if eligible_adjustments and not unresolved and not orphan_counters
            else "incomplete_evidence"
        ),
        "guardrails": [
            "Do not assume a defense will stack the box, blitz, bracket a receiver or change coverage without sourced evidence.",
            "A defensive adjustment is not automatically effective; preserve observed effect, sample size and uncertainty.",
            "A countermeasure is not assumed to work because it is strategically plausible; require sourced observation.",
            "Separate historical observed adjustments from projections about an upcoming matchup.",
            "Do not transfer a past opponent's scheme response to a new opponent without comparable scheme/personnel evidence.",
            "Account for game state, down-and-distance, personnel, injuries, coaching changes and opponent quality.",
            "Do not convert adjustment counts, sample size or confidence into fantasy points or win probability.",
            "Unknown countermeasures and incomplete chains block decision readiness rather than inviting guesses.",
        ],
        "limitations": [
            "Caller-supplied evidence only; no film, charting, tracking, play-by-play or defensive tendency feeds are connected.",
            "A human reviewer must determine whether observed historical responses apply to the upcoming opponent.",
        ],
    }
