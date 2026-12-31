"""Leakage-safe point-in-time fantasy backtesting primitives.

The engine deliberately consumes pregame projection snapshots rather than
reconstructing unavailable historical news/odds from hindsight. All fantasy
point values are supplied by a versioned scoring layer.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from math import isfinite, sqrt
from statistics import mean
from types import MappingProxyType
from collections.abc import Iterable, Mapping, Sequence

POSITIONS = ("QB", "RB", "WR", "TE", "K", "DEF")


def _dt(value: str | datetime) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00")) if isinstance(value, str) else value
    if parsed.tzinfo is None:
        raise ValueError("timestamps must be timezone-aware")
    return parsed.astimezone(UTC)


@dataclass(frozen=True)
class FeatureRecord:
    player_id: str
    position: str
    name: str
    value: float
    observed_at: str
    season: int
    week: int
    feature: str
    source: str

    def __post_init__(self) -> None:
        if self.position not in POSITIONS:
            raise ValueError(f"unsupported fantasy position: {self.position}")
        if not self.player_id or not self.source or not self.feature:
            raise ValueError("player_id, source and feature are required")
        if not isfinite(self.value) or self.week < 0:
            raise ValueError("feature value must be finite and week non-negative")
        _dt(self.observed_at)


@dataclass(frozen=True)
class PregameProjection:
    player_id: str
    position: str
    name: str
    week: int
    projected_points: float
    lower_points: float
    upper_points: float
    issued_at: str
    model_version: str
    scoring_format: str
    source_snapshot: str

    def __post_init__(self) -> None:
        if self.position not in POSITIONS:
            raise ValueError(f"unsupported fantasy position: {self.position}")
        _dt(self.issued_at)
        if not all(isfinite(v) for v in (self.projected_points, self.lower_points, self.upper_points)):
            raise ValueError("projection values must be finite")
        if self.lower_points > self.projected_points or self.projected_points > self.upper_points:
            raise ValueError("projection interval must contain projected_points")
        if not self.model_version or not self.source_snapshot:
            raise ValueError("model_version and source_snapshot are required")


@dataclass(frozen=True)
class ActualResult:
    player_id: str
    position: str
    week: int
    actual_points: float
    finalized_at: str
    source: str
    final: bool = True

    def __post_init__(self) -> None:
        _dt(self.finalized_at)
        if self.position not in POSITIONS:
            raise ValueError(f"unsupported fantasy position: {self.position}")
        if not self.source or not isfinite(self.actual_points):
            raise ValueError("actual result requires a source and finite points")


def eligible_features(
    records: Iterable[FeatureRecord], *, season: int, target_week: int, cutoff: str | datetime
) -> list[FeatureRecord]:
    """Only allow data observed by cutoff and current-season performance through N-1."""
    cutoff_dt = _dt(cutoff)
    accepted: list[FeatureRecord] = []
    for record in records:
        if _dt(record.observed_at) > cutoff_dt:
            continue
        if record.season == season and record.week >= target_week:
            continue
        accepted.append(record)
    return accepted


def validate_pregame_snapshot(
    projections: Sequence[PregameProjection], *, week: int, kickoff_by_player: Mapping[str, str]
) -> None:
    seen: set[str] = set()
    for row in projections:
        if row.week != week:
            raise ValueError("projection week does not match evaluation week")
        if row.player_id in seen:
            raise ValueError(f"duplicate projection for player {row.player_id}")
        seen.add(row.player_id)
        if row.player_id not in kickoff_by_player:
            raise ValueError(f"missing kickoff timestamp for {row.player_id}")
        if _dt(row.issued_at) >= _dt(kickoff_by_player[row.player_id]):
            raise ValueError(f"late projection for {row.player_id}")


def lock_recommendations(
    projections: Sequence[PregameProjection],
    *,
    week: int,
    kickoff_by_player: Mapping[str, str],
) -> tuple[Mapping, ...]:
    """Freeze a deterministic, immutable ranked ledger before outcomes."""
    validate_pregame_snapshot(projections, week=week, kickoff_by_player=kickoff_by_player)
    locked = []
    for position in POSITIONS:
        cohort = sorted(
            (p for p in projections if p.position == position),
            key=lambda p: (-p.projected_points, p.player_id),
        )
        for rank, row in enumerate(cohort, start=1):
            locked.append(MappingProxyType({
                **asdict(row),
                "rank": rank,
                "prediction_key": f"{week}:{position}:{row.player_id}:{row.model_version}",
                "locked": True,
            }))
    return tuple(locked)


def score_locked_recommendations(
    ledger: Sequence[Mapping], results: Sequence[ActualResult]
) -> dict[str, dict]:
    """Score only final results; locked forecast rows are never changed."""
    actuals = {(r.player_id, r.week): r for r in results if r.final}
    grouped: dict[str, list[tuple[int, float, float, int, float, float]]] = {
        p: [] for p in POSITIONS
    }
    for forecast in ledger:
        result = actuals.get((forecast["player_id"], forecast["week"]))
        if result is None or result.position != forecast["position"]:
            continue
        lower = float(forecast.get("lower_points", forecast["projected_points"]))
        upper = float(forecast.get("upper_points", forecast["projected_points"]))
        grouped[result.position].append((
            result.week, float(forecast["projected_points"]),
            result.actual_points, int(forecast["rank"]), lower, upper
        ))
    return {
        position: {
            "n": len(rows),
            "mae": mean(abs(pred - actual) for _, pred, actual, _, _, _ in rows) if rows else None,
            "rmse": sqrt(mean((pred - actual) ** 2 for _, pred, actual, _, _, _ in rows)) if rows else None,
            "bias": mean(pred - actual for _, pred, actual, _, _, _ in rows) if rows else None,
            "prediction_interval_coverage": (
                mean(lower <= actual <= upper for _, _, actual, _, lower, upper in rows)
                if rows else None
            ),
            "mean_prediction_interval_width": (
                mean(upper - lower for _, _, _, _, lower, upper in rows)
                if rows else None
            ),
            "top_12_actual_top_12_hit_rate": _top_k_hit_rate(rows, 12),
        }
        for position, rows in grouped.items()
    }


def _top_k_hit_rate(
    rows: Sequence[tuple[int, float, float, int, float, float]], k: int
) -> float | None:
    """Aggregate weekly top-k overlap; never rank a whole season as one slate."""
    if not rows:
        return None
    by_week: dict[int, list[tuple[float, float, int]]] = {}
    for week, projected, actual, rank, _, _ in rows:
        by_week.setdefault(week, []).append((projected, actual, rank))
    hits = selected = 0
    for week_rows in by_week.values():
        take = min(k, len(week_rows))
        predicted = sorted(week_rows, key=lambda item: item[2])[:take]
        actual = sorted(week_rows, key=lambda item: (-item[1], item[2]))[:take]
        predicted_ids = {id(item) for item in predicted}
        actual_ids = {id(item) for item in actual}
        hits += len(predicted_ids & actual_ids)
        selected += take
    return hits / selected if selected else None


def rolling_bias_update(
    prior_errors: Sequence[float], *, shrinkage: float = 0.25, min_samples: int = 4
) -> float:
    """Conservative bias correction learned only from already-scored weeks."""
    if not 0 < shrinkage <= 1:
        raise ValueError("shrinkage must be in (0, 1]")
    if len(prior_errors) < min_samples:
        return 0.0
    return mean(prior_errors) * shrinkage


def generate_simple_recommendations(
    players: Sequence[Mapping], *, week: int, issued_at: str, model_version: str,
    scoring_format: str = "PPR", prior_points: Mapping[str, Sequence[float]] | None = None,
) -> tuple[PregameProjection, ...]:
    """Transparent baseline; supplied history must contain only games before target week."""
    prior_points = prior_points or {}
    projections = []
    for player in players:
        history = list(prior_points.get(player["player_id"], ()))
        preseason = float(player.get("preseason_prior", 0.0))
        estimate = mean([preseason, *history]) if history else preseason
        spread = max(2.0, abs(estimate) * 0.35)
        projections.append(PregameProjection(
            player_id=str(player["player_id"]),
            position=str(player["position"]),
            name=str(player["name"]),
            week=week,
            projected_points=estimate,
            lower_points=estimate - spread,
            upper_points=estimate + spread,
            issued_at=issued_at,
            model_version=model_version,
            scoring_format=scoring_format,
            source_snapshot=str(player.get("source_snapshot", "explicit-baseline-input")),
        ))
    return tuple(projections)


def prior_week_history(
    results: Sequence[ActualResult], *, target_week: int, as_of: str | datetime,
    position: str | None = None,
) -> dict[str, tuple[float, ...]]:
    """Build learning inputs from prior-week outcomes finalized by the cutoff."""
    cutoff = _dt(as_of)
    grouped: dict[str, list[tuple[int, float]]] = {}
    for row in results:
        if not row.final or row.week >= target_week or _dt(row.finalized_at) > cutoff:
            continue
        if position is not None and row.position != position:
            continue
        grouped.setdefault(row.player_id, []).append((row.week, row.actual_points))
    return {
        player_id: tuple(points for _, points in sorted(rows))
        for player_id, rows in grouped.items()
    }


def generate_adaptive_recommendations(
    players: Sequence[Mapping], *, week: int, issued_at: str, model_version: str,
    scoring_format: str = "Return of the Masters", prior_points: Mapping[str, Sequence[float]] | None = None,
) -> tuple[PregameProjection, ...]:
    """Walk-forward projection with preseason shrinkage and recent-form weighting.

    The target week is never read. Prior results must already have been filtered
    by their finalization timestamp at the forecast cutoff.
    """
    prior_points = prior_points or {}
    projections = []
    for player in players:
        history = [float(x) for x in prior_points.get(str(player["player_id"]), ())]
        preseason = float(player.get("preseason_prior", 0.0))
        if history:
            season_average = mean(history)
            recent_average = mean(history[-3:])
            learned_average = 0.65 * season_average + 0.35 * recent_average
            current_weight = min(0.80, len(history) / (len(history) + 3.0))
            estimate = (1.0 - current_weight) * preseason + current_weight * learned_average
            if len(history) >= 2:
                variance = mean((value - season_average) ** 2 for value in history)
                spread = max(2.0, sqrt(variance) * 1.28)
            else:
                spread = max(2.0, abs(estimate) * 0.35)
        else:
            estimate = preseason
            spread = max(2.0, abs(estimate) * 0.35)
        projections.append(PregameProjection(
            player_id=str(player["player_id"]),
            position=str(player["position"]),
            name=str(player["name"]),
            week=week,
            projected_points=estimate,
            lower_points=estimate - spread,
            upper_points=estimate + spread,
            issued_at=issued_at,
            model_version=model_version,
            scoring_format=scoring_format,
            source_snapshot=str(player.get("source_snapshot", "nflverse-weekly-roster-snapshot")),
        ))
    return tuple(projections)



def prior_projection_errors(
    ledger: Sequence[Mapping], results: Sequence[ActualResult], *,
    target_week: int, as_of: str | datetime,
) -> dict[str, tuple[float, ...]]:
    """Return prior forecast errors whose actual results were final by this cutoff."""
    cutoff = _dt(as_of)
    actuals = {(row.player_id, row.week): row for row in results if row.final}
    grouped: dict[str, list[float]] = {}
    for forecast in ledger:
        if int(forecast["week"]) >= target_week:
            continue
        result = actuals.get((str(forecast["player_id"]), int(forecast["week"])))
        if (
            result is None
            or result.position != str(forecast["position"])
            or _dt(result.finalized_at) > cutoff
        ):
            continue
        position = str(forecast["position"])
        error = float(forecast["projected_points"]) - result.actual_points
        grouped.setdefault(position, []).append(error)
    return {position: tuple(errors) for position, errors in grouped.items()}


def generate_calibrated_recommendations(
    players: Sequence[Mapping], *, week: int, issued_at: str, model_version: str,
    scoring_format: str = "Return of the Masters",
    prior_points: Mapping[str, Sequence[float]] | None = None,
    prior_errors_by_position: Mapping[str, Sequence[float]] | None = None,
    shrinkage: float = 0.25,
    min_bias_samples: int = 20,
) -> tuple[PregameProjection, ...]:
    """Rolling-mean projections corrected by position bias learned from prior weeks."""
    base = generate_simple_recommendations(
        players, week=week, issued_at=issued_at,
        model_version=f"{model_version}-base", scoring_format=scoring_format,
        prior_points=prior_points,
    )
    prior_errors_by_position = prior_errors_by_position or {}
    adjusted = []
    for row in base:
        correction = rolling_bias_update(
            prior_errors_by_position.get(row.position, ()),
            shrinkage=shrinkage,
            min_samples=min_bias_samples,
        )
        delta = -correction
        adjusted.append(PregameProjection(
            player_id=row.player_id,
            position=row.position,
            name=row.name,
            week=row.week,
            projected_points=row.projected_points + delta,
            lower_points=row.lower_points + delta,
            upper_points=row.upper_points + delta,
            issued_at=row.issued_at,
            model_version=model_version,
            scoring_format=row.scoring_format,
            source_snapshot=row.source_snapshot,
        ))
    return tuple(adjusted)



def generate_position_specialist_recommendations(
    players: Sequence[Mapping], *, week: int, issued_at: str, model_version: str,
    scoring_format: str = "Return of the Masters",
    prior_points: Mapping[str, Sequence[float]] | None = None,
    prior_errors_by_position: Mapping[str, Sequence[float]] | None = None,
    shrinkage: float = 0.25,
    min_bias_samples: int = 20,
    defense_weight_cap: float = 0.30,
    defense_prior_smoothing: float = 8.0,
) -> tuple[PregameProjection, ...]:
    """Calibrated skill positions plus a more conservative D/ST trend update.

    D/ST results are more volatile than offensive player results in the initial
    replay, so the defense estimate retains a larger share of its preseason
    team prior. This is a challenger, not a proven production setting.
    """
    prior_points = prior_points or {}
    calibrated = generate_calibrated_recommendations(
        players, week=week, issued_at=issued_at, model_version=model_version,
        scoring_format=scoring_format, prior_points=prior_points,
        prior_errors_by_position=prior_errors_by_position,
        shrinkage=shrinkage, min_bias_samples=min_bias_samples,
    )
    projections = []
    for row, player in zip(calibrated, players, strict=True):
        if row.position != "DEF":
            projections.append(row)
            continue
        history = [float(value) for value in prior_points.get(row.player_id, ())]
        preseason = float(player.get("preseason_prior", 0.0))
        if history:
            season_average = mean(history)
            recent_average = mean(history[-3:])
            learned_average = 0.80 * season_average + 0.20 * recent_average
            current_weight = min(
                defense_weight_cap,
                len(history) / (len(history) + defense_prior_smoothing),
            )
            estimate = (1.0 - current_weight) * preseason + current_weight * learned_average
            variance = mean((value - season_average) ** 2 for value in history)
            spread = max(2.0, sqrt(variance) * 1.28) if len(history) >= 2 else max(
                2.0, abs(estimate) * 0.35
            )
        else:
            estimate = preseason
            spread = max(2.0, abs(estimate) * 0.35)
        projections.append(PregameProjection(
            player_id=row.player_id,
            position=row.position,
            name=row.name,
            week=row.week,
            projected_points=estimate,
            lower_points=estimate - spread,
            upper_points=estimate + spread,
            issued_at=row.issued_at,
            model_version=model_version,
            scoring_format=row.scoring_format,
            source_snapshot=row.source_snapshot,
        ))
    return tuple(projections)


def generate_ewma_recommendations(
    players: Sequence[Mapping], *, week: int, issued_at: str, model_version: str,
    scoring_format: str = "PPR",
    prior_points: Mapping[str, Sequence[float]] | None = None,
    decay: float = 0.70,
    prior_strength: float = 5.0,
) -> tuple[PregameProjection, ...]:
    """Recency-weighted challenger with preseason shrinkage and bounded learning.

    Only caller-supplied prior-week outcomes are used. Newer observations receive
    geometrically greater weight; preseason prior strength limits small-sample swings.
    """
    if not 0 < decay < 1:
        raise ValueError("decay must be in (0, 1)")
    if prior_strength <= 0:
        raise ValueError("prior_strength must be positive")
    prior_points = prior_points or {}
    projections = []
    for player in players:
        history = [float(value) for value in prior_points.get(str(player["player_id"]), ())]
        preseason = float(player.get("preseason_prior", 0.0))
        if history:
            weights = [decay ** (len(history) - index - 1) for index in range(len(history))]
            weighted_recent = sum(value * weight for value, weight in zip(history, weights, strict=True)) / sum(weights)
            effective_weight = min(0.80, len(history) / (len(history) + prior_strength))
            estimate = preseason * (1.0 - effective_weight) + weighted_recent * effective_weight
            residuals = [value - weighted_recent for value in history]
            variance = sum(error * error for error in residuals) / len(residuals)
            spread = max(2.0, sqrt(variance) * 1.28, abs(estimate) * 0.15)
        else:
            estimate = preseason
            spread = max(2.0, abs(estimate) * 0.35)
        projections.append(PregameProjection(
            player_id=str(player["player_id"]), position=str(player["position"]),
            name=str(player["name"]), week=week, projected_points=estimate,
            lower_points=estimate - spread, upper_points=estimate + spread,
            issued_at=issued_at, model_version=model_version,
            scoring_format=scoring_format,
            source_snapshot=str(player.get("source_snapshot", "nflverse-weekly-roster-snapshot")),
        ))
    return tuple(projections)
