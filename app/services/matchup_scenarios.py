"""Strict evaluation of complete, joint lineup-level matchup scenarios.

This module evaluates scenarios supplied by an upstream, evidence-backed model. It does
not invent player distributions, assume independence, or claim calibrated probabilities.
"""

from datetime import UTC, datetime
from math import isclose, isfinite, sqrt

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

MODEL_VERSION = "dna-matchup-joint-scenarios-v1"


class LineupAssignment(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    player_id: str = Field(min_length=1, max_length=160)
    eligible_slots: list[str] = Field(min_length=1)
    eligibility_verified: bool

    @field_validator("player_id")
    @classmethod
    def normalize_player_id(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("player ID must not be blank")
        return normalized

    @field_validator("eligible_slots")
    @classmethod
    def normalize_slots(cls, values: list[str]) -> list[str]:
        normalized = list(dict.fromkeys(value.strip().upper() for value in values if value.strip()))
        if not normalized:
            raise ValueError("verified lineup eligibility must include at least one slot")
        return normalized


class JointMatchupScenario(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    label: str = Field(min_length=1, max_length=120)
    probability: float = Field(gt=0, le=1)
    player_points: dict[str, float] = Field(min_length=1)

    @field_validator("probability")
    @classmethod
    def finite_probability(cls, value: float) -> float:
        if not isfinite(value):
            raise ValueError("scenario probability must be finite")
        return value

    @field_validator("player_points")
    @classmethod
    def finite_points(cls, values: dict[str, float]) -> dict[str, float]:
        if any(not key.strip() or not isfinite(value) or value < 0 for key, value in values.items()):
            raise ValueError("scenario player points must be finite, nonnegative and keyed by player")
        return values


class MatchupScenarioInput(BaseModel):
    """Complete verified lineups and explicit joint player outcomes for one league matchup."""

    model_config = ConfigDict(extra="forbid")

    league_id: str = Field(min_length=1, max_length=160)
    league_configuration_hash: str = Field(pattern=r"^[a-fA-F0-9]{64}$")
    league_truth_verified: bool
    scoring_format: str = Field(min_length=1, max_length=40)
    slot_counts: dict[str, int] = Field(min_length=1)

    @field_validator("slot_counts", mode="before")
    @classmethod
    def validate_raw_slot_counts(cls, values):
        # Pydantic's normal int coercion treats bool as 0/1; reject it before coercion.
        if not isinstance(values, dict):
            return values
        seen: set[str] = set()
        for raw_slot, count in values.items():
            if not isinstance(raw_slot, str) or not raw_slot.strip():
                raise ValueError("league slot names must be nonblank and unique after normalization")
            slot = raw_slot.strip().upper()
            if slot in seen:
                raise ValueError("league slot names must be nonblank and unique after normalization")
            seen.add(slot)
            if isinstance(count, bool) or not isinstance(count, int) or count < 0:
                raise ValueError("league slot counts must be nonnegative integers")
        return values
    user_lineup: dict[str, list[LineupAssignment]] = Field(min_length=1)
    opponent_lineup: dict[str, list[LineupAssignment]] = Field(min_length=1)
    scenarios: list[JointMatchupScenario] = Field(min_length=2)
    lock_at: datetime
    event_cutoff_at: datetime
    issued_at: datetime

    @field_validator("lock_at", "event_cutoff_at", "issued_at")
    @classmethod
    def aware_times(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("matchup timestamps must include a timezone")
        return value.astimezone(UTC)

    @model_validator(mode="after")
    def validate_matchup(self):
        if not self.league_truth_verified:
            raise ValueError("verified league truth is required")
        if self.issued_at >= self.lock_at:
            raise ValueError("matchup forecast must be issued before lineup lock")
        if self.event_cutoff_at < self.lock_at:
            raise ValueError("event cutoff cannot precede lineup lock")
        normalized_counts: dict[str, int] = {}
        for raw_slot, value in self.slot_counts.items():
            slot = raw_slot.strip().upper()
            if not slot or slot in normalized_counts:
                raise ValueError("league slot names must be nonblank and unique after normalization")
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise ValueError("league slot counts must be nonnegative integers")
            normalized_counts[slot] = value
        normalized_counts = {key: value for key, value in normalized_counts.items() if value > 0}
        if not normalized_counts:
            raise ValueError("league must configure at least one active lineup slot")
        all_ids: list[str] = []
        for side_name, lineup in (("user", self.user_lineup), ("opponent", self.opponent_lineup)):
            normalized_lineup: dict[str, list[LineupAssignment]] = {}
            for raw_slot, assignments in lineup.items():
                slot = raw_slot.strip().upper()
                if not slot or slot in normalized_lineup:
                    raise ValueError(f"{side_name} lineup slot names must be nonblank and unique after normalization")
                normalized_lineup[slot] = assignments
            if set(normalized_lineup) != set(normalized_counts):
                raise ValueError(f"{side_name} lineup must contain every configured active slot")
            for slot, expected_count in normalized_counts.items():
                assignments = normalized_lineup[slot]
                if len(assignments) != expected_count:
                    raise ValueError(f"{side_name} lineup slot {slot} is incomplete or overfilled")
                for assignment in assignments:
                    if not assignment.eligibility_verified:
                        raise ValueError(f"{side_name} lineup contains unverified player eligibility")
                    if slot not in assignment.eligible_slots:
                        raise ValueError(f"{side_name} player is not eligible for slot {slot}")
                    all_ids.append(assignment.player_id)
        if len(all_ids) != len(set(all_ids)):
            raise ValueError("a player cannot occupy multiple slots or both sides of the matchup")
        if any(not isclose(sum(s.probability for s in self.scenarios), 1.0, abs_tol=1e-6) for _ in [0]):
            raise ValueError("joint matchup scenario probabilities must sum to 1")
        expected_ids = set(all_ids)
        for scenario in self.scenarios:
            if set(scenario.player_points) != expected_ids:
                raise ValueError("each joint scenario must contain exactly every player in both lineups")
        return self


def _weighted_wilson_interval(probability: float, effective_n: float) -> list[float]:
    """Approximate Monte Carlo sampling interval using Kish effective sample size."""
    if effective_n <= 0:
        raise ValueError("effective scenario sample size must be positive")
    z = 1.959963984540054
    denominator = 1.0 + z * z / effective_n
    center = (probability + z * z / (2.0 * effective_n)) / denominator
    radius = z * sqrt(
        probability * (1.0 - probability) / effective_n
        + z * z / (4.0 * effective_n * effective_n)
    ) / denominator
    return [max(0.0, center - radius), min(1.0, center + radius)]


def analyze_matchup_scenarios(
    matchup: MatchupScenarioInput | dict,
    *,
    now: datetime | None = None,
) -> dict:
    """Score complete lineups from joint outcomes; ties are not counted as wins."""
    validated = MatchupScenarioInput.model_validate(matchup)
    checked_at = now or datetime.now(UTC)
    if checked_at.tzinfo is None or checked_at.utcoffset() is None:
        raise ValueError("now must include a timezone")
    checked_at = checked_at.astimezone(UTC)
    if checked_at < validated.issued_at or checked_at >= validated.lock_at:
        raise ValueError("matchup analysis must occur between issue time and lineup lock")

    def score(lineup: dict[str, list[LineupAssignment]], outcomes: dict[str, float]) -> float:
        return sum(outcomes[item.player_id] for assignments in lineup.values() for item in assignments)

    rows = []
    win = tie = loss = expected_margin = 0.0
    probability_total = sum(item.probability for item in validated.scenarios)
    normalized_probabilities = [
        item.probability / probability_total for item in validated.scenarios
    ]
    for scenario, scenario_probability in zip(
        validated.scenarios, normalized_probabilities, strict=True
    ):
        user_points = score(validated.user_lineup, scenario.player_points)
        opponent_points = score(validated.opponent_lineup, scenario.player_points)
        margin = user_points - opponent_points
        expected_margin += scenario_probability * margin
        if margin > 0:
            win += scenario_probability
        elif margin == 0:
            tie += scenario_probability
        else:
            loss += scenario_probability
        rows.append({
            "label": scenario.label,
            "probability": scenario_probability,
            "user_points": round(user_points, 4),
            "opponent_points": round(opponent_points, 4),
            "margin": round(margin, 4),
        })

    # Weighted effective sample size estimates Monte Carlo precision for the
    # supplied scenario mixture. It does not measure model/data uncertainty.
    effective_sample_size = 1.0 / sum(
        probability ** 2 for probability in normalized_probabilities
    )
    win_interval = _weighted_wilson_interval(win, effective_sample_size)
    tie_interval = _weighted_wilson_interval(tie, effective_sample_size)
    loss_interval = _weighted_wilson_interval(loss, effective_sample_size)

    return {
        "model_version": MODEL_VERSION,
        "event_type": "matchup_win",
        "league_id": validated.league_id,
        "league_configuration_hash": validated.league_configuration_hash.lower(),
        "scoring_format": validated.scoring_format,
        "probability_basis": "supplied_joint_player_outcomes_uncalibrated",
        "is_calibrated": False,
        "user_win_probability": round(win, 6),
        "tie_probability": round(tie, 6),
        "opponent_win_probability": round(loss, 6),
        "effective_scenario_sample_size": round(effective_sample_size, 4),
        "user_win_probability_sampling_95ci": [round(value, 6) for value in win_interval],
        "tie_probability_sampling_95ci": [round(value, 6) for value in tie_interval],
        "opponent_win_probability_sampling_95ci": [round(value, 6) for value in loss_interval],
        "sampling_interval_scope": "Monte Carlo sampling error only; excludes model, source and opponent-behavior uncertainty",
        "expected_point_margin": round(expected_margin, 4),
        "scenario_count": len(rows),
        "scenario_results": rows,
        "limitations": [
            "Requires complete verified starting lineups and league slot configuration.",
            "Joint player outcomes must be supplied by a separately validated distribution model.",
            "Cross-player and game-environment correlations are represented only if encoded in supplied joint scenarios.",
            "This estimate is uncalibrated and is not a guaranteed outcome.",
        ],
    }
