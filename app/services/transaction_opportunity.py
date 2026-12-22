"""Evidence-gated transaction opportunity scoring; not a player recommendation."""
from __future__ import annotations
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
import math

class OpportunityEvidenceState(str, Enum):
    VERIFIED = "verified"
    INFERRED = "inferred"
    CONFLICTED = "conflicted"
    UNKNOWN = "unknown"

@dataclass(frozen=True)
class OpportunitySignal:
    factor: str
    value: float
    source: str
    retrieved_at: datetime
    state: OpportunityEvidenceState

@dataclass(frozen=True)
class TransactionOpportunityAssessment:
    score: float
    band: str
    verified_factors: tuple[str, ...]
    excluded_factors: tuple[str, ...]
    coverage: float
    decision_eligible: bool = False
    explanation: str = "Exploratory signal only; roster and waiver truth plus calibration are required."

_WEIGHTS = {
    "team_urgency": 0.25,
    "role_change": 0.25,
    "usage_trend": 0.20,
    "playoff_leverage": 0.15,
    "opponent_need": 0.15,
}

def assess_transaction_opportunity(signals, *, as_of: datetime,
                                   max_age_hours: int = 24) -> TransactionOpportunityAssessment:
    if as_of.tzinfo is None or as_of.utcoffset() is None:
        raise ValueError("as_of must be timezone-aware")
    if max_age_hours < 0:
        raise ValueError("max_age_hours cannot be negative")
    seen, accepted, excluded = set(), [], []
    for signal in signals:
        if signal.factor not in _WEIGHTS:
            raise ValueError("unsupported opportunity factor")
        if signal.factor in seen:
            raise ValueError("duplicate opportunity factor")
        seen.add(signal.factor)
        if not signal.source.strip():
            raise ValueError("every signal must identify its source")
        if signal.retrieved_at.tzinfo is None or signal.retrieved_at.utcoffset() is None:
            raise ValueError("signal timestamp must be timezone-aware")
        if not math.isfinite(float(signal.value)) or not 0 <= signal.value <= 1:
            raise ValueError("signal values must be between zero and one")
        age = (as_of - signal.retrieved_at).total_seconds() / 3600
        if age < 0 or age > max_age_hours or signal.state != OpportunityEvidenceState.VERIFIED:
            excluded.append(signal.factor)
            continue
        accepted.append(signal)
    weight = sum(_WEIGHTS[s.factor] for s in accepted)
    score = (sum(_WEIGHTS[s.factor] * s.value for s in accepted) / weight) if weight else 0.0
    coverage = weight / sum(_WEIGHTS.values())
    band = "high" if score >= 0.70 else "moderate" if score >= 0.40 else "low"
    return TransactionOpportunityAssessment(
        round(score, 4), band, tuple(s.factor for s in accepted),
        tuple(excluded + [f for f in _WEIGHTS if f not in seen]),
        round(coverage, 4),
    )
