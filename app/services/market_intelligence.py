"""Evidence-gated betting-market context for fantasy matchup scenarios."""
from __future__ import annotations
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
import math

class MarketState(str, Enum):
    VERIFIED = "verified"
    INFERRED = "inferred"
    CONFLICTED = "conflicted"
    UNKNOWN = "unknown"

@dataclass(frozen=True)
class MarketObservation:
    field: str
    value: float
    source: str
    retrieved_at: datetime
    state: MarketState
    sample_size: int | None = None

@dataclass(frozen=True)
class MarketAssessment:
    available: bool
    market: str
    opening_value: float | None
    current_value: float | None
    movement: float | None
    movement_direction: str
    handle_ticket_gap: float | None
    signal: str
    evidence_sources: tuple[str, ...]
    unknown_fields: tuple[str, ...]
    calibrated: bool = False

def assess_market_context(observations, *, market: str, as_of: datetime,
                          max_age_hours: int = 6) -> MarketAssessment:
    """Compare verified opening/current lines and handle/ticket percentages.
    Percent fields use a 0..100 scale. Outputs are descriptive, never an
    independently actionable betting or fantasy recommendation.
    """
    if as_of.tzinfo is None or as_of.utcoffset() is None:
        raise ValueError("as_of must be timezone-aware")
    if max_age_hours < 0:
        raise ValueError("max_age_hours cannot be negative")
    allowed = {"opening", "current", "tickets", "handle"}
    selected = {}
    unknown = []
    for item in observations:
        if item.field not in allowed:
            raise ValueError("unsupported market field")
        if item.field in selected:
            raise ValueError(f"duplicate market observation: {item.field}")
        if not item.source.strip():
            raise ValueError("market observations must identify a source")
        if item.retrieved_at.tzinfo is None or item.retrieved_at.utcoffset() is None:
            raise ValueError("retrieved_at must be timezone-aware")
        if not math.isfinite(float(item.value)):
            raise ValueError("market values must be finite")
        age = (as_of - item.retrieved_at).total_seconds() / 3600
        if age < 0 or age > max_age_hours or item.state != MarketState.VERIFIED:
            unknown.append(item.field)
            continue
        if item.field in {"tickets", "handle"} and not 0 <= item.value <= 100:
            raise ValueError("ticket and handle shares must be between 0 and 100")
        selected[item.field] = item
    required = ("opening", "current", "tickets", "handle")
    missing = tuple(field for field in required if field not in selected)
    if missing:
        return MarketAssessment(False, market, None, None, None, "unknown", None,
                                "insufficient_verified_market_data", (),
                                tuple(dict.fromkeys((*unknown, *missing))))
    opening, current = selected["opening"].value, selected["current"].value
    movement = current - opening
    gap = selected["handle"].value - selected["tickets"].value
    direction = "up" if movement > 0 else "down" if movement < 0 else "unchanged"
    signal = ("handle_share_exceeds_ticket_share" if gap >= 10 else
              "ticket_share_exceeds_handle_share" if gap <= -10 else
              "no_material_handle_ticket_divergence")
    return MarketAssessment(True, market, opening, current, round(movement, 4),
                            direction, round(gap, 4), signal,
                            tuple(selected[f].source for f in required),
                            tuple(unknown))
