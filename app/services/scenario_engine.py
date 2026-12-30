"""Scenario-weighted fantasy decisions with explicit usage, matchup and availability evidence.

This engine computes weighted outcomes from supplied scenarios. It does not fetch live
NFL data or invent scenario probabilities; upstream evidence/modeling must supply them.
"""

from datetime import UTC, datetime, timedelta
from math import isclose, isfinite

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

MODEL_VERSION = "dna-scenario-decision-v1"
LEAGUE_TRUTH_MAX_AGE = timedelta(days=7)
USAGE_MAX_AGE = timedelta(hours=24)
OPPONENT_MAX_AGE = timedelta(hours=24)
AVAILABILITY_MAX_AGE = timedelta(hours=4)
LOW_PROBABILITY_THRESHOLD = 0.20
LOW_CONFIDENCE_THRESHOLD = 0.60


class EvidenceBase(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source: str = Field(min_length=1, max_length=200)
    source_record_id: str = Field(min_length=1, max_length=160)
    retrieved_at: datetime
    confidence: float = Field(ge=0, le=1)

    @field_validator("retrieved_at")
    @classmethod
    def require_aware_timestamp(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("evidence timestamps must include a timezone")
        return value.astimezone(UTC)

    @field_validator("confidence")
    @classmethod
    def require_finite_confidence(cls, value: float) -> float:
        if not isfinite(value):
            raise ValueError("evidence confidence must be finite")
        return value


class PlayerUsageEvidence(EvidenceBase):
    player_id: str = Field(min_length=1, max_length=160)
    snap_share: float = Field(ge=0, le=1)
    route_participation: float = Field(ge=0, le=1)
    target_share: float = Field(ge=0, le=1)
    carries_per_game: float = Field(ge=0, le=60)
    red_zone_touches_per_game: float = Field(ge=0, le=20)
    role: str = Field(min_length=1, max_length=40)

    @field_validator(
        "snap_share",
        "route_participation",
        "target_share",
        "carries_per_game",
        "red_zone_touches_per_game",
    )
    @classmethod
    def require_finite_metrics(cls, value: float) -> float:
        if not isfinite(value):
            raise ValueError("usage metrics must be finite")
        return value


class OpponentWeaknessEvidence(EvidenceBase):
    team: str = Field(min_length=2, max_length=3)
    pressure_rate: float = Field(ge=0, le=1)
    sack_rate: float = Field(ge=0, le=1)
    rush_yards_allowed_per_carry: float = Field(ge=0, le=15)
    te_yards_allowed_per_route: float = Field(ge=0, le=5)
    explosive_pass_rate_allowed: float = Field(ge=0, le=1)
    red_zone_td_rate_allowed: float = Field(ge=0, le=1)

    @field_validator(
        "pressure_rate",
        "sack_rate",
        "rush_yards_allowed_per_carry",
        "te_yards_allowed_per_route",
        "explosive_pass_rate_allowed",
        "red_zone_td_rate_allowed",
    )
    @classmethod
    def require_finite_metrics(cls, value: float) -> float:
        if not isfinite(value):
            raise ValueError("opponent defense metrics must be finite")
        return value

    @field_validator("team")
    @classmethod
    def normalize_team(cls, value: str) -> str:
        return value.strip().upper()


class AvailabilityEvidence(EvidenceBase):
    player_id: str = Field(min_length=1, max_length=160)
    player_status: str = Field(min_length=1, max_length=32)
    quarterback_availability: float = Field(ge=0, le=1)
    offensive_line_availability: float = Field(ge=0, le=1)
    key_weapon_availability: float = Field(ge=0, le=1)
    opponent_front_seven_availability: float = Field(ge=0, le=1)
    opponent_secondary_availability: float = Field(ge=0, le=1)

    @field_validator(
        "quarterback_availability",
        "offensive_line_availability",
        "key_weapon_availability",
        "opponent_front_seven_availability",
        "opponent_secondary_availability",
    )
    @classmethod
    def require_finite_metrics(cls, value: float) -> float:
        if not isfinite(value):
            raise ValueError("availability metrics must be finite")
        return value

    @field_validator("player_status")
    @classmethod
    def normalize_player_status(cls, value: str) -> str:
        normalized = value.strip().lower()
        allowed = {"active", "probable", "questionable", "doubtful", "out", "unknown"}
        if normalized not in allowed:
            raise ValueError("player_status must be a recognized availability state")
        return normalized


class CandidateEvidence(BaseModel):
    model_config = ConfigDict(extra="forbid")

    player_id: str = Field(min_length=1, max_length=160)
    opponent_team: str = Field(min_length=2, max_length=3)
    usage: PlayerUsageEvidence
    opponent: OpponentWeaknessEvidence
    availability: AvailabilityEvidence

    @field_validator("opponent_team")
    @classmethod
    def normalize_opponent_team(cls, value: str) -> str:
        return value.strip().upper()

    @model_validator(mode="after")
    def validate_evidence_identity(self):
        if self.usage.player_id != self.player_id:
            raise ValueError("usage evidence must belong to the candidate player")
        if self.availability.player_id != self.player_id:
            raise ValueError("availability evidence must belong to the candidate player")
        if self.opponent.team != self.opponent_team:
            raise ValueError("opponent weakness evidence must match the candidate's opponent")
        return self


class PairOutcomeScenario(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str = Field(min_length=1, max_length=120)
    probability: float = Field(gt=0, le=1)
    recommended_points: float = Field(ge=0)
    alternative_points: float = Field(ge=0)

    @field_validator("probability", "recommended_points", "alternative_points")
    @classmethod
    def require_finite_values(cls, value: float) -> float:
        if not isfinite(value):
            raise ValueError("scenario probabilities and points must be finite")
        return value


class TeamOutcomeScenario(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str = Field(min_length=1, max_length=120)
    probability: float = Field(gt=0, le=1)
    team_points: float = Field(ge=0)
    opponent_points: float = Field(ge=0)

    @field_validator("probability", "team_points", "opponent_points")
    @classmethod
    def require_finite_values(cls, value: float) -> float:
        if not isfinite(value):
            raise ValueError("team scenario probabilities and points must be finite")
        return value


class ScenarioDecisionInput(BaseModel):
    """Verified two-player comparison with explicit joint player and team scenarios."""

    model_config = ConfigDict(extra="forbid")

    league_id: str = Field(min_length=1, max_length=160)
    league_configuration_hash: str = Field(pattern=r"^[a-fA-F0-9]{64}$")
    league_truth_verified: bool
    league_truth_retrieved_at: datetime
    scoring_format: str = Field(min_length=1, max_length=40)
    lineup_slot: str = Field(min_length=1, max_length=12)
    recommended_player_id: str = Field(min_length=1, max_length=160)
    alternative_player_id: str = Field(min_length=1, max_length=160)
    recommended_eligibility_verified: bool
    alternative_eligibility_verified: bool
    evidence_gate_passed: bool
    candidate_evidence: list[CandidateEvidence] = Field(min_length=2, max_length=2)
    pair_scenarios: list[PairOutcomeScenario] = Field(min_length=2)
    team_scenarios: list[TeamOutcomeScenario] = Field(default_factory=list)
    lock_at: datetime
    recommended_kickoff_at: datetime
    alternative_kickoff_at: datetime

    @field_validator(
        "league_truth_retrieved_at", "lock_at", "recommended_kickoff_at", "alternative_kickoff_at"
    )
    @classmethod
    def require_aware_timestamps(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("decision timestamps must include a timezone")
        return value.astimezone(UTC)

    @model_validator(mode="after")
    def validate_decision_inputs(self):
        if self.recommended_player_id == self.alternative_player_id:
            raise ValueError("the two candidates must be different players")
        if not self.league_truth_verified:
            raise ValueError("verified league truth is required")
        if not self.recommended_eligibility_verified or not self.alternative_eligibility_verified:
            raise ValueError("both candidates must be verified eligible")
        if not self.evidence_gate_passed:
            raise ValueError("the evidence safety gate must pass before scenario analysis")
        if self.lock_at > self.recommended_kickoff_at or self.lock_at > self.alternative_kickoff_at:
            raise ValueError("lineup lock must be no later than either kickoff")
        candidate_ids = {item.player_id for item in self.candidate_evidence}
        if candidate_ids != {self.recommended_player_id, self.alternative_player_id}:
            raise ValueError(
                "usage, opponent and availability evidence are required for both candidates"
            )
        if any(item.availability.player_status == "out" for item in self.candidate_evidence):
            raise ValueError("out candidate cannot be used in a start/sit comparison")
        if not isclose(sum(item.probability for item in self.pair_scenarios), 1.0, abs_tol=1e-6):
            raise ValueError("pair scenario probabilities must sum to 1")
        if self.team_scenarios and not isclose(
            sum(item.probability for item in self.team_scenarios), 1.0, abs_tol=1e-6
        ):
            raise ValueError("team scenario probabilities must sum to 1")
        return self


def build_projection_uncertainty_scenarios(
    *,
    recommended_player_id: str,
    recommended_points: float,
    recommended_standard_deviation: float,
    alternative_player_id: str,
    alternative_points: float,
    alternative_standard_deviation: float,
) -> list[PairOutcomeScenario]:
    """Build an explicitly uncalibrated, bounded two-point projection envelope.

    Each player's low/high outcomes preserve that player's supplied projection mean.
    A zero-point floor is enforced; when the lower tail is floored, the two-point
    distribution is reweighted to preserve the mean. Candidate outcomes are treated
    as independent because no validated correlation input is available here.
    """
    if (
        not recommended_player_id.strip()
        or not alternative_player_id.strip()
        or recommended_player_id == alternative_player_id
    ):
        raise ValueError("projection scenarios require two distinct player identities")
    values = (
        recommended_points,
        recommended_standard_deviation,
        alternative_points,
        alternative_standard_deviation,
    )
    if any(not isfinite(value) for value in values):
        raise ValueError("projection scenario inputs must be finite")
    if recommended_points < 0 or alternative_points < 0:
        raise ValueError("projection means must not be negative")
    if recommended_standard_deviation <= 0 or alternative_standard_deviation <= 0:
        raise ValueError("projection standard deviations must be positive")

    def distribution(mean: float, deviation: float) -> list[tuple[str, float, float]]:
        low = max(0.0, mean - deviation)
        high = mean + deviation
        if high <= low:
            raise ValueError("projection uncertainty cannot form a valid outcome range")
        low_probability = (high - mean) / (high - low)
        high_probability = (mean - low) / (high - low)
        return [
            ("low", low_probability, low),
            ("high", high_probability, high),
        ]

    recommended = distribution(recommended_points, recommended_standard_deviation)
    alternative = distribution(alternative_points, alternative_standard_deviation)
    return [
        PairOutcomeScenario(
            label=f"recommended-{recommended_label}_alternative-{alternative_label}",
            probability=recommended_probability * alternative_probability,
            recommended_points=recommended_value,
            alternative_points=alternative_value,
        )
        for recommended_label, recommended_probability, recommended_value in recommended
        for alternative_label, alternative_probability, alternative_value in alternative
    ]


def _check_freshness(
    retrieved_at: datetime,
    *,
    now: datetime,
    maximum_age: timedelta,
    label: str,
) -> None:
    age = now - retrieved_at
    if age < timedelta(0) or age > maximum_age:
        raise ValueError(f"{label} evidence is stale or future-dated")


def _weighted_quantile(scenarios: list[PairOutcomeScenario], quantile: float) -> float:
    ordered = sorted(
        (
            item.recommended_points - item.alternative_points,
            item.probability,
        )
        for item in scenarios
    )
    cumulative = 0.0
    for value, probability in ordered:
        cumulative += probability
        if cumulative + 1e-12 >= quantile:
            return value
    return ordered[-1][0]


def analyze_scenarios(
    decision: ScenarioDecisionInput,
    *,
    now: datetime | None = None,
) -> dict:
    """Calculate expected points, downside, scenario probabilities and team win chance.

    Team win chance is an uncalibrated scenario-weighted estimate from the supplied
    lineup-level outcomes. It is not inferred from one player's projection differential.
    """
    checked_at = now or datetime.now(UTC)
    if checked_at.tzinfo is None or checked_at.utcoffset() is None:
        raise ValueError("now must include a timezone")
    checked_at = checked_at.astimezone(UTC)
    if checked_at >= decision.lock_at:
        raise ValueError("scenario analysis must be completed before lineup lock")
    if checked_at < decision.league_truth_retrieved_at or (
        checked_at - decision.league_truth_retrieved_at > LEAGUE_TRUTH_MAX_AGE
    ):
        raise ValueError("league truth is stale or future-dated")

    for item in decision.candidate_evidence:
        _check_freshness(
            item.usage.retrieved_at,
            now=checked_at,
            maximum_age=USAGE_MAX_AGE,
            label=f"usage for {item.player_id}",
        )
        _check_freshness(
            item.opponent.retrieved_at,
            now=checked_at,
            maximum_age=OPPONENT_MAX_AGE,
            label=f"opponent defense for {item.player_id}",
        )
        _check_freshness(
            item.availability.retrieved_at,
            now=checked_at,
            maximum_age=AVAILABILITY_MAX_AGE,
            label=f"availability for {item.player_id}",
        )

    expected_recommended = sum(
        item.probability * item.recommended_points for item in decision.pair_scenarios
    )
    expected_alternative = sum(
        item.probability * item.alternative_points for item in decision.pair_scenarios
    )
    differentials = [
        item.recommended_points - item.alternative_points for item in decision.pair_scenarios
    ]
    expected_delta = sum(
        item.probability * differential
        for item, differential in zip(decision.pair_scenarios, differentials, strict=True)
    )
    variance = sum(
        item.probability * (differential - expected_delta) ** 2
        for item, differential in zip(decision.pair_scenarios, differentials, strict=True)
    )
    probability_recommended_wins = sum(
        item.probability
        for item in decision.pair_scenarios
        if item.recommended_points > item.alternative_points
    )
    probability_alternative_wins = sum(
        item.probability
        for item in decision.pair_scenarios
        if item.recommended_points < item.alternative_points
    )
    probability_tie = sum(
        item.probability
        for item in decision.pair_scenarios
        if item.recommended_points == item.alternative_points
    )

    if expected_delta > 0:
        preferred_player_id = decision.recommended_player_id
    elif expected_delta < 0:
        preferred_player_id = decision.alternative_player_id
    else:
        preferred_player_id = None

    confidences = [
        evidence.confidence
        for candidate in decision.candidate_evidence
        for evidence in (candidate.usage, candidate.opponent, candidate.availability)
    ]
    overall_confidence = min(confidences)
    warnings = []
    if overall_confidence < LOW_CONFIDENCE_THRESHOLD:
        warnings.append("one or more critical evidence inputs have low confidence")

    low_probability_scenarios = [
        {
            "label": item.label,
            "probability": item.probability,
            "recommended_points": item.recommended_points,
            "alternative_points": item.alternative_points,
            "point_differential": item.recommended_points - item.alternative_points,
        }
        for item in decision.pair_scenarios
        if item.probability < LOW_PROBABILITY_THRESHOLD
    ]

    if decision.team_scenarios:
        team_win_probability = sum(
            item.probability
            for item in decision.team_scenarios
            if item.team_points > item.opponent_points
        )
        team_tie_probability = sum(
            item.probability
            for item in decision.team_scenarios
            if item.team_points == item.opponent_points
        )
        expected_team_differential = sum(
            item.probability * (item.team_points - item.opponent_points)
            for item in decision.team_scenarios
        )
    else:
        team_win_probability = None
        team_tie_probability = None
        expected_team_differential = None

    return {
        "model_version": MODEL_VERSION,
        "decision_type": "scenario_weighted_start_sit",
        "league_id": decision.league_id,
        "league_configuration_hash": decision.league_configuration_hash.lower(),
        "scoring_format": decision.scoring_format,
        "lineup_slot": decision.lineup_slot.upper(),
        "recommended_player_id": decision.recommended_player_id,
        "alternative_player_id": decision.alternative_player_id,
        "preferred_player_id": preferred_player_id,
        "expected_recommended_points": round(expected_recommended, 4),
        "expected_alternative_points": round(expected_alternative, 4),
        "expected_point_differential": round(expected_delta, 4),
        "differential_standard_deviation": round(variance**0.5, 4),
        "differential_p10": round(_weighted_quantile(decision.pair_scenarios, 0.10), 4),
        "differential_p90": round(_weighted_quantile(decision.pair_scenarios, 0.90), 4),
        "probability_recommended_outscores_alternative": round(probability_recommended_wins, 6),
        "probability_alternative_outscores_recommended": round(probability_alternative_wins, 6),
        "probability_of_player_score_tie": round(probability_tie, 6),
        "team_win_probability": (
            round(team_win_probability, 6) if team_win_probability is not None else None
        ),
        "team_tie_probability": (
            round(team_tie_probability, 6) if team_tie_probability is not None else None
        ),
        "expected_team_point_differential": (
            round(expected_team_differential, 4) if expected_team_differential is not None else None
        ),
        "overall_evidence_confidence": round(overall_confidence, 4),
        "warnings": warnings,
        "low_probability_scenarios": low_probability_scenarios,
        "scenario_labels": [item.label for item in decision.pair_scenarios],
        "evidence_provenance": [
            {
                "player_id": item.player_id,
                "opponent_team": item.opponent_team,
                "usage_source": item.usage.source,
                "usage_retrieved_at": item.usage.retrieved_at.isoformat(),
                "opponent_source": item.opponent.source,
                "opponent_retrieved_at": item.opponent.retrieved_at.isoformat(),
                "availability_source": item.availability.source,
                "availability_retrieved_at": item.availability.retrieved_at.isoformat(),
            }
            for item in decision.candidate_evidence
        ],
        "probability_basis": "scenario_weighted_uncalibrated",
        "limitations": [
            "Scenario probabilities and conditional points are supplied by upstream "
            "modeling; this function does not invent them.",
            "Usage, opponent and availability metrics are validated for provenance "
            "and freshness but are not fetched live here.",
            "These context metrics gate analysis and remain in provenance; they do not "
            "adjust the supplied projection means or scenario probabilities.",
            "Team win probability is only as reliable as the supplied lineup-level "
            "team outcome scenarios.",
            "Calibration requires sufficient independent pre-kickoff predictions "
            "and verified final outcomes.",
        ],
        "checked_at": checked_at.isoformat(),
    }
