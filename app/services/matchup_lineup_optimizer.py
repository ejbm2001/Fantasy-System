"""Roster-constrained matchup win-probability lineup optimizer.

The optimizer exhaustively evaluates distinct starter sets under exact slot
eligibility and locked-player constraints. It never substitutes point-maximizing
lineups for win-probability decisions. Input scenarios must be produced upstream
from verified, point-in-time player outcome distributions.
"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from itertools import combinations
from math import comb, isfinite
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

MODEL_VERSION = "dna-matchup-lineup-optimizer-v1"
_FLEX = {"RB", "WR", "TE"}
_SUPERFLEX = {"QB", "RB", "WR", "TE"}
_TIE_EPSILON = 1e-9
_UNAVAILABLE_STATUSES = {"out", "bye", "inactive", "injured_reserve", "suspended", "pup", "nfi", "cut", "practice_squad"}


class CandidatePlayer(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    player_id: str = Field(min_length=1, max_length=160)
    eligible_positions: list[str] = Field(min_length=1, max_length=6)
    availability_status: Literal["active", "questionable", "doubtful", "out", "bye", "played", "inactive", "injured_reserve", "suspended", "pup", "nfi", "cut", "practice_squad", "unknown"]
    availability_verified: bool

    @field_validator("eligible_positions")
    @classmethod
    def normalize_positions(cls, values: list[str]) -> list[str]:
        allowed = {"QB", "RB", "WR", "TE", "K", "DEF"}
        normalized = list(dict.fromkeys(value.strip().upper() for value in values))
        if not normalized or any(value not in allowed for value in normalized):
            raise ValueError("eligible_positions contains an unsupported position")
        return normalized


class MatchupOutcomeScenario(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    label: str = Field(min_length=1, max_length=120)
    probability: float = Field(gt=0, le=1)
    player_points: dict[str, float] = Field(min_length=1)

    @field_validator("probability", mode="before")
    @classmethod
    def reject_boolean_probability(cls, value):
        if isinstance(value, bool):
            raise ValueError("scenario probability must be numeric, not boolean")
        return value

    @field_validator("probability")
    @classmethod
    def finite_probability(cls, value: float) -> float:
        if not isfinite(value):
            raise ValueError("scenario probability must be finite")
        return value

    @field_validator("player_points", mode="before")
    @classmethod
    def reject_boolean_points(cls, values):
        if not isinstance(values, dict) or any(isinstance(value, bool) for value in values.values()):
            raise ValueError("scenario points must be numeric, not boolean")
        return values

    @field_validator("player_points")
    @classmethod
    def finite_points(cls, values: dict[str, float]) -> dict[str, float]:
        if any(not key.strip() or not isfinite(value) for key, value in values.items()):
            raise ValueError("scenario points must be finite and keyed by player")
        return values


class MatchupLineupOptimizationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    league_id: str = Field(min_length=1, max_length=160)
    team_id: str = Field(min_length=1, max_length=160)
    opponent_team_id: str = Field(min_length=1, max_length=160)
    season: int = Field(ge=2000, le=2100)
    week: int = Field(ge=1, le=22)
    league_truth_verified: bool
    scoring_configuration_hash: str = Field(pattern=r"^[a-fA-F0-9]{64}$")
    as_of: datetime
    lineup_lock_at: datetime
    scenario_generated_at: datetime
    scenario_model_version: str = Field(min_length=1, max_length=160)
    scenario_source_snapshot_sha256: str = Field(pattern=r"^[a-fA-F0-9]{64}$")
    scenario_source_record_ids: list[str] = Field(min_length=1, max_length=100)
    slot_counts: dict[str, int] = Field(min_length=1)
    roster: list[CandidatePlayer] = Field(min_length=1, max_length=24)
    opponent_lineup: dict[str, str] = Field(min_length=1, max_length=20)
    opponent_eligible_positions: dict[str, list[str]] = Field(default_factory=dict, max_length=20)
    locked_assignments: dict[str, str] = Field(default_factory=dict)
    scenarios: list[MatchupOutcomeScenario] = Field(min_length=2, max_length=10000)
    max_candidate_sets: int = Field(default=50000, ge=1, le=500000)
    max_candidate_scenario_evaluations: int = Field(default=20000000, ge=1, le=100000000)

    @field_validator("as_of", "lineup_lock_at", "scenario_generated_at")
    @classmethod
    def aware_times(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("lineup timestamps must include a timezone")
        return value.astimezone(UTC)

    @field_validator("slot_counts", mode="before")
    @classmethod
    def validate_slots(cls, values):
        if not isinstance(values, dict) or not values:
            raise ValueError("slot_counts must be a non-empty object")
        allowed = {"QB", "RB", "WR", "TE", "K", "DEF", "FLEX", "SUPERFLEX"}
        seen = set()
        for raw, count in values.items():
            if not isinstance(raw, str) or not raw.strip():
                raise ValueError("slot names must be nonblank")
            key = raw.strip().upper()
            if key in seen or key not in allowed:
                raise ValueError("slot names must be unique supported positions")
            seen.add(key)
            if isinstance(count, bool) or not isinstance(count, int) or count < 0:
                raise ValueError("slot counts must be nonnegative integers")
        return {key: count for key, count in ((k.strip().upper(), v) for k, v in values.items()) if count}

    @model_validator(mode="after")
    def validate_scope(self):
        if any(not value.strip() for value in (
            self.league_id, self.team_id, self.opponent_team_id, self.scenario_model_version
        )):
            raise ValueError("league, team and scenario model identities must be nonblank")
        if any(not player.player_id.strip() for player in self.roster):
            raise ValueError("roster player IDs must be nonblank")
        if not self.league_truth_verified:
            raise ValueError("verified league truth is required")
        if self.team_id == self.opponent_team_id:
            raise ValueError("user and opponent team identities must differ")
        if self.as_of >= self.lineup_lock_at:
            raise ValueError("optimization must be issued before lineup lock")
        if self.scenario_generated_at > self.as_of:
            raise ValueError("scenario distribution cannot be generated after decision cutoff")
        if self.as_of - self.scenario_generated_at > timedelta(minutes=15):
            raise ValueError("scenario distribution is stale at decision cutoff")
        if len(set(self.scenario_source_record_ids)) != len(self.scenario_source_record_ids) or any(
            not record_id.strip() for record_id in self.scenario_source_record_ids
        ):
            raise ValueError("scenario source record IDs must be unique and nonblank")
        ids = [player.player_id for player in self.roster]
        if len(ids) != len(set(ids)):
            raise ValueError("roster player IDs must be unique")
        if any(not player.availability_verified or player.availability_status == "unknown" for player in self.roster):
            raise ValueError("every candidate requires verified availability")
        slots = [f"{pos}{index + 1}" for pos, count in self.slot_counts.items() for index in range(count)]
        if not slots:
            raise ValueError("at least one active lineup slot is required")
        if set(self.opponent_lineup) != set(slots):
            raise ValueError("opponent lineup must fill the exact configured slot set")
        if len(set(self.opponent_lineup.values())) != len(self.opponent_lineup):
            raise ValueError("opponent lineup cannot use a player more than once")
        if any(not player_id.strip() for player_id in self.opponent_lineup.values()):
            raise ValueError("opponent player IDs must be nonblank")
        if set(self.opponent_eligible_positions) != set(self.opponent_lineup.values()):
            raise ValueError("opponent eligibility must cover every opponent starter exactly")
        for slot, player_id in self.opponent_lineup.items():
            eligible = {value.strip().upper() for value in self.opponent_eligible_positions[player_id]}
            position = _slot_position(slot)
            if not eligible:
                raise ValueError("opponent starter is not verified eligible for its slot")
            if position == "FLEX":
                is_eligible = bool(_FLEX.intersection(eligible))
            elif position == "SUPERFLEX":
                is_eligible = bool(_SUPERFLEX.intersection(eligible))
            else:
                is_eligible = position in eligible
            if not is_eligible:
                raise ValueError("opponent starter is not verified eligible for its slot")
        if set(self.locked_assignments) - set(slots):
            raise ValueError("locked assignment references an undefined lineup slot")
        if len(set(self.locked_assignments.values())) != len(self.locked_assignments):
            raise ValueError("locked assignments cannot reuse a player")
        roster_by_id = {player.player_id: player for player in self.roster}
        for slot, player_id in self.locked_assignments.items():
            player = roster_by_id.get(player_id)
            if player is None or player.availability_status in _UNAVAILABLE_STATUSES:
                raise ValueError("locked player must be on the available roster")
            if not _eligible(player, _slot_position(slot)):
                raise ValueError("locked player is not eligible for the locked slot")
        expected = set(ids) | set(self.opponent_lineup.values())
        if len(expected) != len(ids) + len(self.opponent_lineup):
            raise ValueError("user and opponent player identities must be disjoint")
        if abs(sum(row.probability for row in self.scenarios) - 1.0) > 1e-6:
            raise ValueError("scenario probabilities must sum to one")
        if any(set(row.player_points) != expected for row in self.scenarios):
            raise ValueError("every scenario must include every roster candidate and opponent starter exactly")
        return self


def _slot_position(slot: str) -> str:
    return "".join(character for character in slot if not character.isdigit())


def _eligible(player: CandidatePlayer, position: str) -> bool:
    if position == "FLEX":
        return bool(_FLEX.intersection(player.eligible_positions))
    if position == "SUPERFLEX":
        return bool(_SUPERFLEX.intersection(player.eligible_positions))
    return position in player.eligible_positions


def _assignment_for_subset(players: tuple[CandidatePlayer, ...], slots: list[str], locked: dict[str, str]) -> dict[str, str] | None:
    by_id = {player.player_id: player for player in players}
    assigned = dict(locked)
    used = set(locked.values())
    if any(player_id not in by_id for player_id in used):
        return None
    remaining = [slot for slot in slots if slot not in assigned]
    remaining.sort(key=lambda slot: (sum(
        1 for player in players if player.player_id not in used and _eligible(player, _slot_position(slot))
    ), slot))

    def place(index: int) -> bool:
        if index == len(remaining):
            return True
        slot = remaining[index]
        choices = [
            player for player in players
            if player.player_id not in used and _eligible(player, _slot_position(slot))
        ]
        for player in sorted(choices, key=lambda item: item.player_id):
            assigned[slot] = player.player_id
            used.add(player.player_id)
            if place(index + 1):
                return True
            used.remove(player.player_id)
            del assigned[slot]
        return False

    return assigned if place(0) else None


def optimize_matchup_lineup(
    request: MatchupLineupOptimizationRequest | dict,
) -> dict:
    """Choose a legal starter set maximizing scenario-weighted matchup win probability.

    Ties are not counted as wins. If the exhaustive candidate-set cap is exceeded,
    the function fails closed rather than returning a possibly suboptimal lineup.
    """
    payload = MatchupLineupOptimizationRequest.model_validate(request)
    slots = [f"{pos}{index + 1}" for pos, count in payload.slot_counts.items() for index in range(count)]
    starter_count = len(slots)
    locked_ids = set(payload.locked_assignments.values())
    available = tuple(
        player for player in payload.roster
        if player.availability_status not in _UNAVAILABLE_STATUSES
        and (player.availability_status != "played" or player.player_id in locked_ids)
    )
    if len(available) < starter_count:
        raise ValueError("not enough available roster players to fill lineup")
    eligible_count = comb(len(available), starter_count)
    if eligible_count > payload.max_candidate_sets:
        raise ValueError("candidate-set cap exceeded; no potentially suboptimal lineup returned")
    if eligible_count * len(payload.scenarios) > payload.max_candidate_scenario_evaluations:
        raise ValueError("scenario evaluation budget exceeded; no potentially suboptimal lineup returned")

    opponent_ids = tuple(payload.opponent_lineup.values())
    scenario_rows = payload.scenarios
    best = None
    expected_points_best = None
    evaluated = 0
    feasible = 0
    for subset in combinations(available, starter_count):
        subset_ids = {player.player_id for player in subset}
        if not locked_ids.issubset(subset_ids):
            continue
        assignment = _assignment_for_subset(subset, slots, payload.locked_assignments)
        if assignment is None:
            continue
        feasible += 1
        user_ids = tuple(assignment[slot] for slot in slots)
        wins = ties = losses = expected_margin = expected_user_points = 0.0
        for scenario in scenario_rows:
            points = scenario.player_points
            user_score = sum(points[player_id] for player_id in user_ids)
            opponent_score = sum(points[player_id] for player_id in opponent_ids)
            margin = user_score - opponent_score
            weight = scenario.probability
            expected_user_points += weight * user_score
            expected_margin += weight * margin
            if margin > _TIE_EPSILON:
                wins += weight
            elif margin < -_TIE_EPSILON:
                losses += weight
            else:
                ties += weight
        evaluated += 1
        record = {
            "assignment": assignment,
            "user_win_probability": wins,
            "tie_probability": ties,
            "opponent_win_probability": losses,
            "expected_point_margin": expected_margin,
            "expected_user_points": expected_user_points,
        }
        key = (wins, expected_margin, expected_user_points, tuple(sorted(user_ids)))
        if best is None or key > best[0]:
            best = (key, record)
        points_key = (expected_user_points, expected_margin, wins, tuple(sorted(user_ids)))
        if expected_points_best is None or points_key > expected_points_best[0]:
            expected_points_best = (points_key, record)

    if best is None:
        raise ValueError("no legal lineup satisfies roster eligibility and locked assignments")
    selected = best[1]
    return {
        "model_version": MODEL_VERSION,
        "league_id": payload.league_id,
        "team_id": payload.team_id,
        "opponent_team_id": payload.opponent_team_id,
        "season": payload.season,
        "week": payload.week,
        "scoring_configuration_hash": payload.scoring_configuration_hash.lower(),
        "as_of": payload.as_of.isoformat(),
        "scenario_generated_at": payload.scenario_generated_at.isoformat(),
        "scenario_model_version": payload.scenario_model_version,
        "scenario_source_snapshot_sha256": payload.scenario_source_snapshot_sha256.lower(),
        "scenario_source_record_ids": payload.scenario_source_record_ids,
        "objective": "maximize_scenario_weighted_matchup_win_probability",
        "probability_basis": "supplied_joint_player_outcomes",
        "is_calibrated": False,
        "user_win_probability": round(selected["user_win_probability"], 6),
        "tie_probability": round(selected["tie_probability"], 6),
        "opponent_win_probability": round(selected["opponent_win_probability"], 6),
        "expected_point_margin": round(selected["expected_point_margin"], 4),
        "expected_user_points": round(selected["expected_user_points"], 4),
        "starters": [
            {"slot": slot, "player_id": selected["assignment"][slot],
             "locked": slot in payload.locked_assignments}
            for slot in slots
        ],
        "expected_points_optimal_alternative": {
            "user_win_probability": round(expected_points_best[1]["user_win_probability"], 6),
            "expected_point_margin": round(expected_points_best[1]["expected_point_margin"], 4),
            "expected_user_points": round(expected_points_best[1]["expected_user_points"], 4),
            "player_ids": sorted(expected_points_best[1]["assignment"].values()),
        },
        "candidate_sets_examined": evaluated,
        "feasible_lineups": feasible,
        "scenario_count": len(scenario_rows),
        "limitations": [
            "Scenario probabilities are uncalibrated unless independently validated upstream.",
            "Scenario quality and cross-player dependence are inherited from the supplied distribution model.",
            "Questionable and doubtful players require their availability risk to be reflected in scenario outcomes.",
            "This optimizer does not acquire waiver players or modify a live lineup.",
            "IDP lineup slots are not supported by this optimizer version.",
        ],
    }
