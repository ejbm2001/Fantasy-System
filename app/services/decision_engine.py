"""Transparent start/sit comparison from sourced, same-format player projections.

This is a decision-support calculation, not a calibrated team-win model. It must only
run after league truth, eligibility and the evidence safety gate have been verified.
"""

from datetime import UTC, datetime, timedelta
from enum import StrEnum
from math import erf, isfinite, sqrt

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.services.kicker_gate import KickerGateInput, evaluate_kicker_gate
from app.services.scenario_engine import ScenarioDecisionInput, analyze_scenarios

MODEL_VERSION = "dna-start-sit-normal-v1"
PROJECTION_MAX_AGE = timedelta(hours=6)
LEAGUE_TRUTH_MAX_AGE = timedelta(days=7)
NORMAL_P10_Z = 1.2815515655446004


class ScoringFormat(StrEnum):
    PPR = "ppr"
    HALF_PPR = "half_ppr"
    NON_PPR = "non_ppr"
    CUSTOM = "custom"


class PlayerProjection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    player_id: str = Field(min_length=1, max_length=160)
    projected_points: float
    standard_deviation: float = Field(gt=0, le=40)
    source: str = Field(min_length=1, max_length=200)
    source_record_id: str = Field(min_length=1, max_length=160)
    retrieved_at: datetime

    @field_validator("projected_points", "standard_deviation")
    @classmethod
    def require_finite(cls, value: float) -> float:
        if not isfinite(value):
            raise ValueError("projection values must be finite")
        return value

    @field_validator("retrieved_at")
    @classmethod
    def require_aware_timestamp(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("retrieved_at must include a timezone")
        return value.astimezone(UTC)


class StartSitComparisonInput(BaseModel):
    """All inputs required to compare two already-eligible lineup candidates."""

    model_config = ConfigDict(extra="forbid")

    league_id: str = Field(min_length=1, max_length=160)
    league_configuration_hash: str = Field(pattern=r"^[a-fA-F0-9]{64}$")
    league_truth_verified: bool
    league_truth_retrieved_at: datetime
    scoring_format: ScoringFormat
    lineup_slot: str = Field(min_length=1, max_length=12)
    recommended_candidate: PlayerProjection
    alternative_candidate: PlayerProjection
    recommended_eligibility_verified: bool
    alternative_eligibility_verified: bool
    decision_gate_passed: bool
    lock_at: datetime
    recommended_kickoff_at: datetime
    alternative_kickoff_at: datetime
    projection_correlation: float = Field(default=0.0, ge=-0.95, le=0.95)

    @field_validator(
        "league_truth_retrieved_at",
        "lock_at",
        "recommended_kickoff_at",
        "alternative_kickoff_at",
    )
    @classmethod
    def require_aware_timestamps(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("timestamps must include a timezone")
        return value.astimezone(UTC)

    @model_validator(mode="after")
    def validate_pair(self):
        if self.recommended_candidate.player_id == self.alternative_candidate.player_id:
            raise ValueError("the two candidates must be different players")
        if not self.league_truth_verified:
            raise ValueError("verified league truth is required")
        if not self.recommended_eligibility_verified or not self.alternative_eligibility_verified:
            raise ValueError("both candidates must be verified eligible for the lineup slot")
        if not self.decision_gate_passed:
            raise ValueError("the evidence safety gate must pass before comparison")
        if self.lock_at > self.recommended_kickoff_at or self.lock_at > self.alternative_kickoff_at:
            raise ValueError("lineup lock must be no later than either kickoff")
        return self


def _utc(value: datetime) -> datetime:
    return value.astimezone(UTC)


def _normal_cdf(value: float) -> float:
    return 0.5 * (1.0 + erf(value / sqrt(2.0)))


def compare_start_sit(
    comparison: StartSitComparisonInput,
    *,
    now: datetime | None = None,
) -> dict:
    """Return expected edge, uncertainty interval and modeled head-to-head probability.

    The probability is a normal-approximation estimate that candidate A outscores B.
    It is not calibrated until validated against a sufficiently large historical
    prediction ledger and must never be represented as team win probability.
    """
    checked_at = now or datetime.now(UTC)
    if checked_at.tzinfo is None or checked_at.utcoffset() is None:
        raise ValueError("now must include a timezone")
    checked_at = _utc(checked_at)

    if checked_at >= _utc(comparison.lock_at):
        raise ValueError("start/sit comparison must be made before lineup lock")
    if checked_at - _utc(comparison.league_truth_retrieved_at) > LEAGUE_TRUTH_MAX_AGE:
        raise ValueError("league truth is stale")
    if checked_at < _utc(comparison.league_truth_retrieved_at):
        raise ValueError("league truth timestamp is in the future")

    projections = (comparison.recommended_candidate, comparison.alternative_candidate)
    for projection in projections:
        age = checked_at - _utc(projection.retrieved_at)
        if age < timedelta(0) or age > PROJECTION_MAX_AGE:
            raise ValueError(f"projection for {projection.player_id} is stale or future-dated")

    first = comparison.recommended_candidate
    second = comparison.alternative_candidate
    delta = first.projected_points - second.projected_points
    variance = (
        first.standard_deviation**2
        + second.standard_deviation**2
        - 2.0
        * comparison.projection_correlation
        * first.standard_deviation
        * second.standard_deviation
    )
    if variance <= 0 or not isfinite(variance):
        raise ValueError("projection uncertainty must produce a positive finite variance")
    difference_sd = sqrt(variance)
    probability_first_wins = _normal_cdf(delta / difference_sd)

    if delta > 0:
        preferred = first.player_id
        edge = "recommended_candidate"
    elif delta < 0:
        preferred = second.player_id
        edge = "alternative_candidate"
    else:
        preferred = None
        edge = "no_projected_edge"

    return {
        "model_version": MODEL_VERSION,
        "decision_type": "start_sit",
        "league_id": comparison.league_id,
        "league_configuration_hash": comparison.league_configuration_hash.lower(),
        "scoring_format": comparison.scoring_format.value,
        "lineup_slot": comparison.lineup_slot.upper(),
        "recommended_player_id": first.player_id,
        "alternative_player_id": second.player_id,
        "preferred_player_id": preferred,
        "edge_direction": edge,
        "expected_point_differential": round(delta, 4),
        "differential_p10": round(delta - NORMAL_P10_Z * difference_sd, 4),
        "differential_p90": round(delta + NORMAL_P10_Z * difference_sd, 4),
        "probability_recommended_candidate_outscores_alternative": round(probability_first_wins, 6),
        "probability_basis": "normal_approximation_uncalibrated",
        "is_team_win_probability": False,
        "decision_value_points": round(abs(delta), 4),
        "checked_at": checked_at.isoformat(),
        "limitations": [
            "Uses supplied projections; it does not fetch or verify provider data.",
            "Requires a separately passed evidence safety gate and verified eligibility.",
            "Head-to-head probability is an uncalibrated normal approximation.",
            "Correlation is an explicit modeling assumption, not an observed fact.",
            "Custom scoring is accepted only when upstream projections already use that format.",
        ],
    }


def analyze_start_sit_scenarios(
    decision: ScenarioDecisionInput | dict,
    *,
    now: datetime | None = None,
) -> dict:
    """Route scenario-weighted analysis through the primary decision-engine service."""
    validated = ScenarioDecisionInput.model_validate(decision)
    return analyze_scenarios(validated, now=now)


def evaluate_kicker_candidate(
    decision: KickerGateInput | dict,
    *,
    now: datetime | None = None,
) -> dict:
    """Route mandatory kicker pre-finalization checks through the primary engine."""
    validated = KickerGateInput.model_validate(decision)
    return evaluate_kicker_gate(validated, now=now)
