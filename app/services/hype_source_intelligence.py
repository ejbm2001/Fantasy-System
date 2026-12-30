"""Evidence-first media/source evaluation primitives for D.N.A.

This module is deliberately provider-agnostic and uses only the Python standard
library. Persistence, scheduled collection, and API integration are separate
work items; these functions never fetch or infer claims from the web.
"""
from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
from math import isfinite
from statistics import median
from urllib.parse import urlsplit
import re


@dataclass(frozen=True)
class SourceClaim:
    """An immutable, attributable claim captured from a public source."""

    publisher_url: str
    publisher_name: str
    author_name: str | None
    subject: str
    claim_type: str
    claim_text: str
    published_at: datetime
    captured_at: datetime
    forecast_probability: float | None = None
    observed_outcome: bool | None = None
    correction_of: str | None = None

    def __post_init__(self) -> None:
        if not self.publisher_url.strip() or not self.publisher_name.strip():
            raise ValueError("publisher identity and URL are required")
        if not self.subject.strip() or not self.claim_type.strip() or not self.claim_text.strip():
            raise ValueError("subject, claim type, and claim text are required")
        if self.published_at.tzinfo is None or self.captured_at.tzinfo is None:
            raise ValueError("claim timestamps must be timezone-aware")
        if self.published_at > self.captured_at:
            raise ValueError("publication time cannot be after capture time")
        if self.forecast_probability is not None:
            _validate_probability(self.forecast_probability)


@dataclass(frozen=True)
class SourceScore:
    status: str
    sample_size: int
    accuracy: float | None
    brier_score: float | None
    baseline_brier_score: float | None
    brier_improvement: float | None
    note: str


def _validate_probability(value: float) -> None:
    if not isinstance(value, (int, float)) or not isfinite(value) or not 0.0 <= value <= 1.0:
        raise ValueError("probability must be a finite number from 0 to 1")


def _host(url: str) -> str:
    parsed = urlsplit(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("publisher URL must be an absolute HTTP(S) URL")
    return parsed.hostname.lower().removeprefix("www.")


def claim_fingerprint(claim: SourceClaim) -> str:
    """Stable deduplication key; author and publisher prevent false attribution."""
    parts = (
        _host(claim.publisher_url),
        (claim.author_name or "").strip().casefold(),
        claim.subject.strip().casefold(),
        claim.claim_type.strip().casefold(),
        re.sub(r"\s+", " ", claim.claim_text).strip().casefold(),
        claim.published_at.isoformat(),
    )
    return sha256("|".join(parts).encode("utf-8")).hexdigest()


def deduplicate_claims(claims: Iterable[SourceClaim]) -> list[SourceClaim]:
    """Remove exact same-source duplicates while preserving first-seen order.

    Syndicated copies on different publishers are intentionally not merged:
    callers need provenance to identify the original report and republications.
    """
    seen: set[str] = set()
    unique: list[SourceClaim] = []
    for claim in claims:
        key = claim_fingerprint(claim)
        if key not in seen:
            seen.add(key)
            unique.append(claim)
    return unique


def coverage_lift(current_count: int, historical_counts: Sequence[int]) -> dict[str, float | bool | int | str]:
    """Compare current coverage volume with a historical median baseline."""
    if current_count < 0 or any(value < 0 for value in historical_counts):
        raise ValueError("coverage counts cannot be negative")
    if not historical_counts:
        return {
            "status": "insufficient_baseline",
            "current_count": current_count,
            "baseline_median": 0.0,
            "lift": 0.0,
            "elevated": False,
        }
    baseline = float(median(historical_counts))
    if baseline == 0:
        lift = float(current_count) if current_count else 0.0
    else:
        lift = current_count / baseline
    # Coverage is only a descriptive narrative feature, never a loss prediction.
    elevated = current_count >= 3 and lift >= 2.0
    return {
        "status": "measured",
        "current_count": current_count,
        "baseline_median": baseline,
        "lift": round(lift, 4),
        "elevated": elevated,
    }


def score_binary_forecasts(
    probabilities: Sequence[float],
    outcomes: Sequence[bool],
    *,
    baseline_probabilities: Sequence[float] | None = None,
    minimum_sample: int = 20,
) -> SourceScore:
    """Evaluate comparable binary forecasts with Brier score and calibration guard.

    Lower Brier is better. The function refuses mismatched samples and does not
    label a source reliable/unreliable below the configured sample threshold.
    """
    if minimum_sample < 1:
        raise ValueError("minimum_sample must be at least 1")
    if len(probabilities) != len(outcomes):
        raise ValueError("probabilities and outcomes must have equal lengths")
    if baseline_probabilities is not None and len(baseline_probabilities) != len(outcomes):
        raise ValueError("baseline and source forecasts must use the same outcomes")
    for probability in probabilities:
        _validate_probability(probability)
    if baseline_probabilities is not None:
        for probability in baseline_probabilities:
            _validate_probability(probability)

    n = len(outcomes)
    if n == 0:
        return SourceScore("insufficient_sample", 0, None, None, None, None,
                           "No resolved, comparable forecasts.")
    brier = sum((p - int(y)) ** 2 for p, y in zip(probabilities, outcomes)) / n
    accuracy = sum((p >= 0.5) == bool(y) for p, y in zip(probabilities, outcomes)) / n
    baseline_brier = None
    improvement = None
    if baseline_probabilities is not None:
        baseline_brier = sum(
            (p - int(y)) ** 2 for p, y in zip(baseline_probabilities, outcomes)
        ) / n
        improvement = baseline_brier - brier

    if n < minimum_sample:
        return SourceScore(
            "insufficient_sample", n, accuracy, brier, baseline_brier, improvement,
            f"Need at least {minimum_sample} comparable resolved forecasts; do not rate source reliability yet.",
        )
    return SourceScore(
        "measured", n, accuracy, brier, baseline_brier, improvement,
        "Category- and horizon-specific score; lower Brier is better. Not a judgment about intent.",
    )


def score_source_claims(
    claims: Sequence[SourceClaim],
    *,
    claim_type: str,
    minimum_sample: int = 20,
) -> SourceScore:
    """Score only resolved claims of one explicitly selected prediction category."""
    eligible = [
        claim for claim in claims
        if claim.claim_type == claim_type
        and claim.forecast_probability is not None
        and claim.observed_outcome is not None
    ]
    return score_binary_forecasts(
        [float(claim.forecast_probability) for claim in eligible],
        [bool(claim.observed_outcome) for claim in eligible],
        minimum_sample=minimum_sample,
    )
