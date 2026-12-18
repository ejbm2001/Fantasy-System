"""Preseason storyline and team-dominance research primitives for D.N.A.

Transparent, timestamped evidence scoring only. This does not generate win
probabilities or assert that media narratives cause results.
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
from math import isfinite
from urllib.parse import urlsplit
import re

DOMINANCE_CATEGORIES = frozenset({
    "quarterback", "coaching", "offensive_line", "defensive_strength",
    "skill_position", "roster_depth", "health", "schedule",
    "market_expectation", "team_continuity",
})


@dataclass(frozen=True)
class StorylineEvidence:
    team: str
    category: str
    source_name: str
    source_url: str
    author_name: str | None
    evidence_type: str
    direction: float
    strength: float
    source_reliability: float
    published_at: datetime
    captured_at: datetime
    summary: str
    related_claim_id: str | None = None

    def __post_init__(self) -> None:
        if not self.team.strip() or not self.source_name.strip() or not self.summary.strip():
            raise ValueError("team, source name, and evidence summary are required")
        if self.category not in DOMINANCE_CATEGORIES:
            raise ValueError(f"unsupported dominance category: {self.category}")
        if self.evidence_type not in {"verified_fact", "reported_fact", "projection", "opinion", "rumor"}:
            raise ValueError("unsupported evidence type")
        if self.published_at.tzinfo is None or self.captured_at.tzinfo is None:
            raise ValueError("evidence timestamps must be timezone-aware")
        if self.published_at > self.captured_at:
            raise ValueError("publication time cannot be after capture time")
        if not -1.0 <= self.direction <= 1.0:
            raise ValueError("direction must be between -1 and 1")
        _validate_unit(self.strength, "strength")
        _validate_unit(self.source_reliability, "source_reliability")
        parsed = urlsplit(self.source_url)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise ValueError("source URL must be an absolute HTTP(S) URL")


@dataclass(frozen=True)
class TeamDominanceAssessment:
    team: str
    as_of: datetime
    evidence_count: int
    category_count: int
    evidence_score: float | None
    hype_gap: float | None
    confidence: str
    category_scores: Mapping[str, float]
    limitations: tuple[str, ...]


def _validate_unit(value: float, name: str) -> None:
    if not isinstance(value, (int, float)) or not isfinite(value) or not 0.0 <= value <= 1.0:
        raise ValueError(f"{name} must be a finite number from 0 to 1")


def storyline_fingerprint(item: StorylineEvidence) -> str:
    host = urlsplit(item.source_url).hostname.lower().removeprefix("www.")
    parts = (
        host, (item.author_name or "").strip().casefold(),
        item.team.strip().casefold(), item.category, item.evidence_type,
        re.sub(r"\\s+", " ", item.summary).strip().casefold(),
        item.published_at.isoformat(),
    )
    return sha256("|".join(parts).encode("utf-8")).hexdigest()


def deduplicate_storylines(items: Iterable[StorylineEvidence]) -> list[StorylineEvidence]:
    seen: set[str] = set()
    unique: list[StorylineEvidence] = []
    for item in items:
        key = storyline_fingerprint(item)
        if key not in seen:
            seen.add(key)
            unique.append(item)
    return unique


def assess_team_dominance(
    team: str,
    evidence: Iterable[StorylineEvidence],
    *,
    as_of: datetime,
    category_weights: Mapping[str, float] | None = None,
    hype_index: float | None = None,
    minimum_evidence: int = 8,
) -> TeamDominanceAssessment:
    """Return a research index, never a win probability or guaranteed ranking."""
    if as_of.tzinfo is None:
        raise ValueError("as_of must be timezone-aware")
    if minimum_evidence < 1:
        raise ValueError("minimum_evidence must be at least 1")
    if hype_index is not None:
        _validate_unit(hype_index, "hype_index")

    weights = dict(category_weights or {category: 1.0 for category in DOMINANCE_CATEGORIES})
    if not weights or any(key not in DOMINANCE_CATEGORIES for key in weights):
        raise ValueError("weights must use supported dominance categories")
    for value in weights.values():
        _validate_unit(value, "category weight")
    if sum(weights.values()) <= 0:
        raise ValueError("at least one category weight must be positive")

    eligible = deduplicate_storylines(
        item for item in evidence
        if item.team.casefold() == team.casefold()
        and item.published_at <= as_of
        and item.category in weights
    )
    type_weight = {
        "verified_fact": 1.0, "reported_fact": 0.8, "projection": 0.55,
        "opinion": 0.3, "rumor": 0.1,
    }
    by_category: dict[str, list[tuple[float, float]]] = {}
    for item in eligible:
        weight = item.strength * item.source_reliability * type_weight[item.evidence_type]
        if weight > 0:
            by_category.setdefault(item.category, []).append((item.direction, weight))

    category_scores = {
        category: sum(direction * weight for direction, weight in values)
        / sum(weight for _, weight in values)
        for category, values in by_category.items()
    }
    active_weights = {key: weights[key] for key in category_scores if weights[key] > 0}
    if active_weights:
        normalized = sum(category_scores[key] * active_weights[key] for key in active_weights)
        normalized /= sum(active_weights.values())
        evidence_score = round((normalized + 1.0) / 2.0, 4)
    else:
        evidence_score = None

    category_count = len(category_scores)
    if len(eligible) < minimum_evidence or category_count < 3:
        confidence = "insufficient_evidence"
    elif len(eligible) >= 20 and category_count >= 6:
        confidence = "higher"
    else:
        confidence = "moderate"

    hype_gap = round(hype_index - evidence_score, 4) if hype_index is not None and evidence_score is not None else None
    limitations: list[str] = []
    if confidence == "insufficient_evidence":
        limitations.append("Insufficient independent evidence or category coverage.")
    if hype_index is None:
        limitations.append("No independently measured hype index; narrative gap unavailable.")
    limitations.append("Evidence index is not a win, playoff, or fantasy-points probability.")
    limitations.append("Roster, injury, schedule, coaching, and depth-chart facts require ongoing refresh.")
    return TeamDominanceAssessment(
        team=team, as_of=as_of, evidence_count=len(eligible),
        category_count=category_count, evidence_score=evidence_score,
        hype_gap=hype_gap, confidence=confidence,
        category_scores=category_scores, limitations=tuple(limitations),
    )
