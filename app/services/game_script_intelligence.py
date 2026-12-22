"""Pregame game-script hypotheses and postgame script-breaker diagnostics.

Probabilities are heuristic scenario weights until the Prediction Ledger has enough
verified, held-out game outcomes to calibrate them. They must remain explanatory-only.
"""
from __future__ import annotations
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
import math


class ScriptState(str, Enum):
    VERIFIED = "verified"
    INFERRED = "inferred"
    CONFLICTED = "conflicted"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class ScriptEvidence:
    game_id: str
    home_team: str
    away_team: str
    total: float
    home_spread: float
    source: str
    retrieved_at: datetime
    state: ScriptState


@dataclass(frozen=True)
class ScriptHypothesis:
    name: str
    probability: float
    description: str


@dataclass(frozen=True)
class GameScriptForecast:
    game_id: str
    hypotheses: tuple[ScriptHypothesis, ...]
    evidence_source: str
    retrieved_at: datetime
    confidence_label: str = "uncalibrated_heuristic"
    decision_eligible: bool = False


@dataclass(frozen=True)
class ScriptBreakerResult:
    game_id: str
    predicted_script: str
    observed_script: str
    was_broken: bool
    explanation: str


def forecast_game_scripts(evidence: ScriptEvidence, *, as_of: datetime,
                          max_age_hours: int = 6) -> GameScriptForecast:
    if as_of.tzinfo is None or as_of.utcoffset() is None:
        raise ValueError("as_of must be timezone-aware")
    if evidence.retrieved_at.tzinfo is None or evidence.retrieved_at.utcoffset() is None:
        raise ValueError("retrieved_at must be timezone-aware")
    if evidence.state != ScriptState.VERIFIED:
        raise ValueError("game script requires verified market evidence")
    if not evidence.source.strip() or not evidence.game_id.strip():
        raise ValueError("game and source identity are required")
    age = (as_of - evidence.retrieved_at).total_seconds() / 3600
    if age < 0 or age > max_age_hours:
        raise ValueError("game script market evidence is stale or future-dated")
    if not math.isfinite(evidence.total) or not math.isfinite(evidence.home_spread):
        raise ValueError("market values must be finite")
    if evidence.total < 20 or evidence.total > 75 or abs(evidence.home_spread) > 25:
        raise ValueError("market values are outside supported NFL bounds")

    # Home spread is conventionally negative when the home team is favored.
    favorite_margin = -evidence.home_spread
    shootout = (evidence.total - 44.0) / 7.0
    favorite_control = favorite_margin / 7.0
    close_game = 1.0 - min(abs(favorite_margin) / 14.0, 1.0)
    raw = {
        "high_scoring": 0.25 + shootout * 0.55,
        "favorite_controls": 0.25 + favorite_control * 0.45,
        "competitive_game": 0.35 + close_game * 0.35,
        "low_scoring": 0.25 - shootout * 0.45,
    }
    # Stable softmax turns transparent heuristic scores into normalized weights.
    peak = max(raw.values())
    exp = {key: math.exp(value - peak) for key, value in raw.items()}
    denom = sum(exp.values())
    labels = {
        "high_scoring": "Elevated scoring environment; pace and efficiency drive ceiling.",
        "favorite_controls": "Favorite leads for meaningful stretches; trailing side may pass more.",
        "competitive_game": "Game remains within one score for much of the contest.",
        "low_scoring": "Lower-scoring environment; efficiency and defensive events matter more.",
    }
    hypotheses = tuple(
        ScriptHypothesis(name, round(exp[name] / denom, 4), labels[name])
        for name in raw
    )
    return GameScriptForecast(evidence.game_id, hypotheses, evidence.source,
                              evidence.retrieved_at)


def classify_observed_script(home_points: int, away_points: int) -> str:
    if min(home_points, away_points) < 0:
        raise ValueError("final scores cannot be negative")
    total = home_points + away_points
    margin = abs(home_points - away_points)
    if total >= 55:
        return "high_scoring"
    if total <= 30:
        return "low_scoring"
    if margin <= 7:
        return "competitive_game"
    return "favorite_controls"


def evaluate_script_breaker(forecast: GameScriptForecast, *,
                            home_points: int, away_points: int) -> ScriptBreakerResult:
    if not forecast.hypotheses:
        raise ValueError("forecast has no hypotheses")
    predicted = max(forecast.hypotheses, key=lambda item: item.probability).name
    observed = classify_observed_script(home_points, away_points)
    broken = predicted != observed
    explanation = (
        f"Observed {observed}; pregame top hypothesis was {predicted}."
        if broken else f"Observed script matched the pregame top hypothesis ({predicted})."
    )
    return ScriptBreakerResult(forecast.game_id, predicted, observed, broken, explanation)
