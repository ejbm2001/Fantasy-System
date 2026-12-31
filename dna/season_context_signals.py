"""Leakage-safe candidate features for season-context research.

This module deliberately emits context features only. It does not alter projections
or assign narrative/motivation multipliers. Features remain experimental until
walk-forward evaluation demonstrates incremental value.
"""
from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from math import isfinite


def _before_cutoff(timestamp: str | None, cutoff: str) -> bool:
    if not timestamp:
        return False
    try:
        observed = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
        limit = datetime.fromisoformat(cutoff.replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return False
    if observed.tzinfo is None or limit.tzinfo is None:
        return False
    return observed <= limit


def build_playcaller_context_features(
    *,
    previous_playcaller_id: str | None,
    current_playcaller_id: str | None,
    previous_tendencies: Mapping[str, float],
    current_tendencies: Mapping[str, float],
    previous_observed_at: str | None,
    current_observed_at: str | None,
    forecast_cutoff: str,
) -> dict[str, object]:
    """Return point-in-time playcaller continuity and tendency features.

    Tendency values are caller/team-season rates supplied by an upstream,
    provenance-aware materializer. Previous tendencies are reusable only when
    the same playcaller is retained. New-caller tendencies are not transferred
    from the coach's prior team because historical evidence suggests team
    production is not portable across organizations.
    """
    previous_valid = _before_cutoff(previous_observed_at, forecast_cutoff)
    current_valid = _before_cutoff(current_observed_at, forecast_cutoff)
    same_caller = bool(
        previous_playcaller_id
        and current_playcaller_id
        and previous_playcaller_id == current_playcaller_id
    )
    result: dict[str, object] = {
        "feature_status": "experimental_context_only",
        "same_playcaller": same_caller,
        "previous_tendencies_eligible": bool(same_caller and previous_valid),
        "current_tendencies_eligible": current_valid,
        "playcaller_changed": bool(
            previous_playcaller_id
            and current_playcaller_id
            and previous_playcaller_id != current_playcaller_id
        ),
        "tendency_deltas": {},
    }
    if not same_caller or not previous_valid:
        return result

    deltas: dict[str, float] = {}
    if current_valid:
        for name in sorted(set(previous_tendencies) & set(current_tendencies)):
            old, new = previous_tendencies[name], current_tendencies[name]
            if (
                isinstance(old, (int, float))
                and not isinstance(old, bool)
                and isinstance(new, (int, float))
                and not isinstance(new, bool)
                and isfinite(float(old))
                and isfinite(float(new))
            ):
                deltas[name] = float(new) - float(old)
    result["prior_tendencies"] = {
        name: float(value)
        for name, value in previous_tendencies.items()
        if isinstance(value, (int, float))
        and not isinstance(value, bool)
        and isfinite(float(value))
    }
    result["tendency_deltas"] = deltas
    return result
