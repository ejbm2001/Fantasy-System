"""Paired, same-player and same-scoring fantasy projection benchmarks."""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Iterable
from datetime import UTC, datetime
from typing import Any


def _number(value: Any, field: str) -> float:
    result = float(value)
    if not math.isfinite(result):
        raise ValueError(f"{field} must be finite")
    return result


def build_platform_projection_snapshot(
    *,
    platform_name: str,
    source_record_id: str,
    player_id: str,
    position: str,
    projected_points: float,
    scoring_format: str,
    league_configuration_hash: str,
    observed_at: datetime,
    retrieved_at: datetime,
    issued_at: datetime,
) -> dict:
    """Validate and freeze a platform baseline at the same forecast cutoff as D.N.A."""
    for name, value in (
        ("observed_at", observed_at),
        ("retrieved_at", retrieved_at),
        ("issued_at", issued_at),
    ):
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError(f"{name} must include a timezone")
    if not platform_name.strip() or not source_record_id.strip() or not player_id.strip():
        raise ValueError("platform, source record and player identity are required")
    if not position.strip() or not league_configuration_hash.strip():
        raise ValueError("position and league configuration hash are required")
    normalized_scoring = scoring_format.strip().lower()
    if normalized_scoring not in {"ppr", "half_ppr", "non_ppr", "custom"}:
        raise ValueError("unsupported scoring format")
    if observed_at > issued_at or retrieved_at > issued_at:
        raise ValueError("platform projection must be observed and retrieved by the forecast cutoff")
    if retrieved_at < observed_at:
        raise ValueError("platform retrieval cannot precede the observation time")
    return {
        "platform_name": platform_name.strip(),
        "source_record_id": source_record_id.strip(),
        "player_id": player_id.strip(),
        "position": position.strip().upper(),
        "projected_points": _number(projected_points, "platform projected_points"),
        "scoring_format": normalized_scoring,
        "league_configuration_hash": league_configuration_hash,
        "observed_at": observed_at.astimezone(UTC).isoformat(),
        "retrieved_at": retrieved_at.astimezone(UTC).isoformat(),
        "captured_at": issued_at.astimezone(UTC).isoformat(),
        "comparison_status": "paired_same_player_same_scoring",
    }


def _metrics(pairs: list[tuple[float, float]]) -> dict:
    if not pairs:
        return {
            "count": 0,
            "mae": None,
            "rmse": None,
            "mean_error": None,
        }
    errors = [predicted - actual for predicted, actual in pairs]
    return {
        "count": len(pairs),
        "mae": sum(abs(error) for error in errors) / len(errors),
        "rmse": math.sqrt(sum(error * error for error in errors) / len(errors)),
        "mean_error": sum(errors) / len(errors),
    }


def platform_projection_comparison_report(
    rows: Iterable[tuple[Any, Any | None]],
) -> dict:
    """Compare D.N.A. and platform MAE/RMSE on the exact same resolved player outcomes.

    Each row is (PredictionRow, PredictionOutcomeRow | None). Only immutable platform
    snapshots that match player identity, position and scoring are admitted.
    """
    by_platform: dict[tuple[str, str], list[dict]] = defaultdict(list)
    captured_count = 0
    unresolved_count = 0
    excluded_mismatch_count = 0
    for prediction, outcome in rows:
        snapshot = (prediction.evidence_snapshot or {}).get("platform_projection")
        if not isinstance(snapshot, dict):
            continue
        captured_count += 1
        if outcome is None:
            unresolved_count += 1
            continue
        if (
            snapshot.get("player_id") != prediction.subject_id
            or snapshot.get("position") != (prediction.position or "").upper()
            or snapshot.get("scoring_format") != prediction.scoring_format
        ):
            excluded_mismatch_count += 1
            continue
        try:
            dna_points = _number(prediction.predicted_value, "dna projected points")
            platform_points = _number(snapshot["projected_points"], "platform projected points")
            actual_points = _number(outcome.actual_value, "actual points")
        except (KeyError, TypeError, ValueError):
            excluded_mismatch_count += 1
            continue
        by_platform[(snapshot["platform_name"], snapshot["scoring_format"])].append(
            {
                "position": prediction.position or "UNKNOWN",
                "dna": dna_points,
                "platform": platform_points,
                "actual": actual_points,
            }
        )

    results = {}
    for (platform_name, scoring_format), records in sorted(by_platform.items()):
        dna_pairs = [(row["dna"], row["actual"]) for row in records]
        platform_pairs = [(row["platform"], row["actual"]) for row in records]
        dna_abs = [abs(dna - actual) for dna, actual in dna_pairs]
        platform_abs = [abs(platform - actual) for platform, actual in platform_pairs]
        dna_wins = sum(dna_error < platform_error for dna_error, platform_error in zip(dna_abs, platform_abs))
        platform_wins = sum(platform_error < dna_error for dna_error, platform_error in zip(dna_abs, platform_abs))
        ties = len(records) - dna_wins - platform_wins
        by_position = {}
        for position in sorted({row["position"] for row in records}):
            subset = [row for row in records if row["position"] == position]
            by_position[position] = {
                "dna": _metrics([(row["dna"], row["actual"]) for row in subset]),
                "platform": _metrics([(row["platform"], row["actual"]) for row in subset]),
                "paired_count": len(subset),
            }
        dna_metrics = _metrics(dna_pairs)
        platform_metrics = _metrics(platform_pairs)
        results.setdefault(platform_name, {})[scoring_format] = {
            "paired_count": len(records),
            "dna": dna_metrics,
            "platform": platform_metrics,
            "mae_advantage_points": (
                platform_metrics["mae"] - dna_metrics["mae"]
                if dna_metrics["mae"] is not None and platform_metrics["mae"] is not None
                else None
            ),
            "dna_lower_absolute_error_count": dna_wins,
            "platform_lower_absolute_error_count": platform_wins,
            "ties": ties,
            "dna_lower_error_rate": dna_wins / len(records) if records else None,
            "by_position": by_position,
        }
    return {
        "status": "paired_diagnostic" if results else "awaiting_paired_outcomes",
        "baseline": "user_selected_fantasy_platform",
        "comparison_rule": "same player, position, scoring format, league configuration and actual outcome",
        "grouping": "platform and scoring_format",
        "platforms": results,
        "captured_platform_baselines": captured_count,
        "unresolved_platform_baselines": unresolved_count,
        "excluded_mismatched_or_invalid_baselines": excluded_mismatch_count,
        "limitations": [
            "Only platform projections captured with immutable pre-kickoff timestamps are eligible.",
            "A platform baseline is not inferred when it was not captured.",
            "MAE/RMSE measure point accuracy, not start/sit decision value or matchup win probability.",
            "Results are diagnostic until sample size, season coverage and paired uncertainty are evaluated.",
        ],
    }
