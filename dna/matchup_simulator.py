"""Leakage-conscious Monte Carlo matchup evaluation for candidate fantasy lineups.

This engine compares already-legal candidate lineups against a weighted opponent
lineup distribution. It is a decision-evaluation layer, not a player projection
model or a substitute for verified league/provider inputs.
"""
from __future__ import annotations

from datetime import datetime
from math import isfinite, sqrt
import random
import re
from statistics import mean, pstdev
from collections.abc import Mapping, Sequence

MODEL_VERSION = "dna-matchup-monte-carlo-v1"


def _finite_number(value: object, field: str, *, minimum: float | None = None) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(float(value)):
        raise ValueError(f"{field} must be a finite number")
    result = float(value)
    if minimum is not None and result < minimum:
        raise ValueError(f"{field} must be at least {minimum}")
    return result


def _timestamp(value: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (TypeError, ValueError) as exc:
        raise ValueError("as_of must be an ISO-8601 timestamp") from exc
    if parsed.tzinfo is None:
        raise ValueError("as_of must include a timezone")
    return parsed


def _lineup(value: Mapping, field: str) -> dict[str, str]:
    if not isinstance(value, Mapping) or not value:
        raise ValueError(f"{field} must be a non-empty slot-to-player mapping")
    result = {}
    for slot, player_id in value.items():
        if not isinstance(slot, str) or not slot.strip():
            raise ValueError(f"{field} contains an invalid slot")
        if not isinstance(player_id, str) or not player_id.strip():
            raise ValueError(f"{field} contains an invalid player ID")
        result[slot.strip().upper()] = player_id.strip()
    if len(set(result.values())) != len(result):
        raise ValueError(f"{field} cannot start a player more than once")
    return result


def _lineup_collection(values: Sequence[Mapping], field: str) -> list[dict[str, str]]:
    if isinstance(values, (str, bytes)) or not values:
        raise ValueError(f"{field} must contain at least one lineup")
    lineups = [_lineup(value, f"{field}[{index}]") for index, value in enumerate(values)]
    slot_sets = {tuple(sorted(lineup)) for lineup in lineups}
    if len(slot_sets) != 1:
        raise ValueError(f"all {field} must use the same lineup slots")
    return lineups


def _wilson_interval(successes: float, trials: int, z: float = 1.959963984540054) -> tuple[float, float]:
    proportion = successes / trials
    denominator = 1.0 + z * z / trials
    center = (proportion + z * z / (2.0 * trials)) / denominator
    radius = z * sqrt(
        proportion * (1.0 - proportion) / trials + z * z / (4.0 * trials * trials)
    ) / denominator
    return max(0.0, center - radius), min(1.0, center + radius)


def simulate_matchup_decisions(payload: Mapping) -> dict:
    """Estimate each candidate lineup's win probability against opponent lineup mix.

    Player outcomes use normal marginal distributions plus a shared standard-normal
    game factor for players with the same correlation_group. The loading controls
    the share of each player's variance exposed to that common factor. This is an
    explicit approximation; production promotion requires empirically calibrated
    player distributions and game/team correlation parameters.
    """
    if not isinstance(payload, Mapping):
        raise ValueError("payload must be a mapping")
    if payload.get("evidence_status") != "verified":
        raise ValueError("matchup simulation requires verified evidence status")
    as_of = payload.get("as_of")
    if not isinstance(as_of, str):
        raise ValueError("as_of must be an ISO-8601 timestamp")
    _timestamp(as_of)
    scoring_hash = payload.get("scoring_configuration_hash")
    if not isinstance(scoring_hash, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", scoring_hash):
        raise ValueError("scoring_configuration_hash must be a SHA-256 hex digest")

    own = _lineup_collection(payload.get("own_lineups", ()), "own_lineups")
    opponent = _lineup_collection(payload.get("opponent_lineups", ()), "opponent_lineups")
    if set(own[0]) != set(opponent[0]):
        raise ValueError("own and opponent lineups must use identical scoring slots")
    own_players = {player_id for lineup in own for player_id in lineup.values()}
    opponent_players = {player_id for lineup in opponent for player_id in lineup.values()}
    if own_players.intersection(opponent_players):
        raise ValueError("a player cannot appear on both teams in the same matchup")
    weights = payload.get("opponent_lineup_weights")
    if weights is None:
        weights = [1.0] * len(opponent)
    if not isinstance(weights, Sequence) or isinstance(weights, (str, bytes)) or len(weights) != len(opponent):
        raise ValueError("opponent_lineup_weights must match opponent_lineups")
    weights = [_finite_number(weight, "opponent lineup weight", minimum=0.0) for weight in weights]
    if sum(weights) <= 0:
        raise ValueError("opponent lineup weights must have a positive sum")
    weight_total = sum(weights)
    if not isfinite(weight_total):
        raise ValueError("opponent lineup weights must have a finite positive sum")
    cumulative_weights = []
    running = 0.0
    for weight in weights:
        running += weight / weight_total
        cumulative_weights.append(running)

    distributions = payload.get("player_distributions")
    if not isinstance(distributions, Mapping) or not distributions:
        raise ValueError("player_distributions must be a non-empty mapping")
    player_ids = {
        player_id for lineup in own + opponent for player_id in lineup.values()
    }
    if not player_ids.issubset(distributions):
        raise ValueError("every lineup player must have a forecast distribution")
    normalized = {}
    for player_id in player_ids:
        row = distributions[player_id]
        if not isinstance(row, Mapping):
            raise ValueError(f"distribution for {player_id} must be a mapping")
        if row.get("forecast_verified") is not True or row.get("availability_verified") is not True:
            raise ValueError(f"forecast and availability must be verified for {player_id}")
        loading = _finite_number(row.get("correlation_loading", 0.0), "correlation_loading", minimum=0.0)
        if loading > 1:
            raise ValueError("correlation_loading must be between 0 and 1")
        group = row.get("correlation_group")
        if group is not None and (not isinstance(group, str) or not group.strip()):
            raise ValueError("correlation_group must be a non-empty string or null")
        floor = row.get("floor")
        ceiling = row.get("ceiling")
        floor = None if floor is None else _finite_number(floor, "floor")
        ceiling = None if ceiling is None else _finite_number(ceiling, "ceiling")
        if floor is not None and ceiling is not None and floor > ceiling:
            raise ValueError("player floor cannot exceed ceiling")
        normalized[player_id] = {
            "mean": _finite_number(row.get("mean"), "mean"),
            "stddev": _finite_number(row.get("stddev"), "stddev", minimum=0.0),
            "loading": loading if group else 0.0,
            "group": group,
            "floor": floor,
            "ceiling": ceiling,
        }

    iterations = payload.get("iterations", 20000)
    if isinstance(iterations, bool) or not isinstance(iterations, int) or not 1000 <= iterations <= 500000:
        raise ValueError("iterations must be an integer between 1000 and 500000")
    seed = payload.get("seed", 0)
    if isinstance(seed, bool) or not isinstance(seed, int):
        raise ValueError("seed must be an integer")

    rng = random.Random(seed)
    group_names = sorted({
        row["group"] for row in normalized.values() if row["group"] is not None
    })
    results = {
        index: {"wins": 0, "ties": 0, "losses": 0, "margins": [], "own_points": []}
        for index in range(len(own))
    }
    opponent_points = []
    for _ in range(iterations):
        common = {group: rng.gauss(0.0, 1.0) for group in group_names}
        sampled = {}
        for player_id, row in normalized.items():
            residual_scale = sqrt(max(0.0, 1.0 - row["loading"] ** 2))
            value = row["mean"] + row["stddev"] * (
                row["loading"] * common[row["group"]] if row["group"] else 0.0
            )
            value += row["stddev"] * residual_scale * rng.gauss(0.0, 1.0)
            if row["floor"] is not None:
                value = max(row["floor"], value)
            if row["ceiling"] is not None:
                value = min(row["ceiling"], value)
            sampled[player_id] = value

        draw = rng.random()
        opponent_index = next(
            (index for index, threshold in enumerate(cumulative_weights) if draw <= threshold),
            len(opponent) - 1,
        )
        opp_score = sum(sampled[player_id] for player_id in opponent[opponent_index].values())
        opponent_points.append(opp_score)
        for index, lineup in enumerate(own):
            own_score = sum(sampled[player_id] for player_id in lineup.values())
            margin = own_score - opp_score
            row = results[index]
            row["own_points"].append(own_score)
            row["margins"].append(margin)
            if margin > 1e-9:
                row["wins"] += 1
            elif margin < -1e-9:
                row["losses"] += 1
            else:
                row["ties"] += 1

    evaluated = []
    for index, row in results.items():
        half_wins = row["wins"] + 0.5 * row["ties"]
        low, high = _wilson_interval(half_wins, iterations)
        evaluated.append({
            "lineup_index": index,
            "lineup": own[index],
            "win_probability": half_wins / iterations,
            "win_probability_95ci": [low, high],
            "win_rate_excluding_ties": row["wins"] / max(1, row["wins"] + row["losses"]),
            "tie_probability": row["ties"] / iterations,
            "loss_probability": row["losses"] / iterations,
            "expected_points": mean(row["own_points"]),
            "expected_margin": mean(row["margins"]),
            "margin_stddev": pstdev(row["margins"]),
        })
    expected_points_choice = max(
        evaluated, key=lambda row: (row["expected_points"], row["win_probability"], row["lineup_index"])
    )
    best = max(
        evaluated, key=lambda row: (row["win_probability"], row["expected_margin"], row["expected_points"])
    )
    for row in evaluated:
        row["win_probability_lift_vs_expected_points_choice"] = (
            row["win_probability"] - expected_points_choice["win_probability"]
        )
    evaluated.sort(
        key=lambda row: (-row["win_probability"], -row["expected_margin"], -row["expected_points"], row["lineup_index"])
    )
    return {
        "model_version": MODEL_VERSION,
        "objective": "maximize_matchup_win_probability",
        "is_production_validated": False,
        "evidence_status": "verified",
        "as_of": as_of,
        "scoring_configuration_hash": scoring_hash.lower(),
        "iterations": iterations,
        "seed": seed,
        "opponent_lineup_count": len(opponent),
        "opponent_lineup_weights_normalized": [weight / weight_total for weight in weights],
        "opponent_expected_points": mean(opponent_points),
        "expected_points_optimal_lineup_index": expected_points_choice["lineup_index"],
        "recommended_lineup_index": best["lineup_index"],
        "win_probability_advantage_over_expected_points_choice": best["win_probability"] - expected_points_choice["win_probability"],
        "candidate_results": evaluated,
        "limitations": [
            "Requires externally validated legal candidate lineups and exact league-scoring distributions.",
            "Normal marginal outcomes and one-factor game correlations are approximations, not learned player-level distributions.",
            "Opponent lineup weights must come from verified opponent roster and decision evidence.",
            "No historical fantasy matchup or prospective live validation is implied by this simulation.",
        ],
    }
