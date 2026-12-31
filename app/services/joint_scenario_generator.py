"""Joint full-lineup scenario generation with explicit conditional assumptions.

Each shared game-environment regime is sampled across every rostered starter. Player
outcomes are conditionally independent within a regime; the regime mixture captures
shared script/pace/weather conditions. This is a transparent baseline, not a learned
cross-player covariance model or a calibrated probability distribution.
"""
from __future__ import annotations

import random
from datetime import UTC, datetime, timedelta
from math import isfinite

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.services.matchup_scenarios import (
    JointMatchupScenario,
    LineupAssignment,
    MatchupScenarioInput,
)


class GameEnvironmentDistribution(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    label: str = Field(min_length=1, max_length=120)
    probability: float = Field(gt=0, le=1)
    player_outcomes: dict[str, list[float]] = Field(default_factory=dict)
    joint_outcome_samples: list[dict[str, float]] | None = None
    source: str = Field(min_length=1, max_length=160)
    source_record_id: str = Field(min_length=1, max_length=160)
    model_version: str = Field(min_length=1, max_length=80)
    retrieved_at: datetime
    confidence: float = Field(ge=0, le=1)

    @field_validator("retrieved_at")
    @classmethod
    def aware_timestamp(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("environment retrieval timestamp must include a timezone")
        return value.astimezone(UTC)

    @field_validator("probability", "confidence")
    @classmethod
    def finite_unit_interval(cls, value: float) -> float:
        if not isfinite(value):
            raise ValueError("environment probability and confidence must be finite")
        return value

    @field_validator("player_outcomes")
    @classmethod
    def finite_player_outcomes(cls, values: dict[str, list[float]]) -> dict[str, list[float]]:
        if any(
            not player_id.strip()
            or len(outcomes) < 2
            or any(not isfinite(float(points)) or float(points) < 0 for points in outcomes)
            for player_id, outcomes in values.items()
        ):
            raise ValueError("each player requires at least two finite, nonnegative outcome samples")
        return values

    @field_validator("joint_outcome_samples")
    @classmethod
    def finite_joint_samples(
        cls, samples: list[dict[str, float]] | None
    ) -> list[dict[str, float]] | None:
        if samples is None:
            return None
        if len(samples) < 2 or any(
            not row
            or any(
                not player_id.strip()
                or not isfinite(float(points))
                or float(points) < 0
                for player_id, points in row.items()
            )
            for row in samples
        ):
            raise ValueError("joint outcome samples require at least two complete finite nonnegative rows")
        expected = set(samples[0])
        if any(set(row) != expected for row in samples):
            raise ValueError("every joint outcome sample must contain the same player identities")
        return samples

    @model_validator(mode="after")
    def require_outcome_distribution(self):
        if not self.player_outcomes and not self.joint_outcome_samples:
            raise ValueError("provide player_outcomes or joint_outcome_samples")
        if self.player_outcomes and self.joint_outcome_samples:
            if set(self.player_outcomes) != set(self.joint_outcome_samples[0]):
                raise ValueError("independent and joint distributions must cover the same players")
        return self


class JointScenarioGenerationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    league_id: str = Field(min_length=1, max_length=160)
    league_configuration_hash: str = Field(pattern=r"^[a-fA-F0-9]{64}$")
    scoring_format: str = Field(min_length=1, max_length=40)
    slot_counts: dict[str, int] = Field(min_length=1)
    user_lineup: dict[str, list[LineupAssignment]] = Field(min_length=1)
    opponent_lineup: dict[str, list[LineupAssignment]] = Field(min_length=1)
    issued_at: datetime
    lock_at: datetime
    event_cutoff_at: datetime
    environments: list[GameEnvironmentDistribution] = Field(min_length=1, max_length=20)
    samples_per_environment: int = Field(default=100, ge=10, le=500)
    random_seed: int = Field(default=20261229, ge=0, le=2**32 - 1)

    @field_validator("issued_at", "lock_at", "event_cutoff_at")
    @classmethod
    def aware_times(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("scenario generation timestamps must include a timezone")
        return value.astimezone(UTC)

    @model_validator(mode="after")
    def validate_environment_scope(self):
        if not self.issued_at < self.lock_at <= self.event_cutoff_at:
            raise ValueError("forecast issue, lineup lock and event cutoff times are inconsistent")
        if abs(sum(item.probability for item in self.environments) - 1.0) > 1e-6:
            raise ValueError("game-environment probabilities must sum to 1")
        if len({item.label for item in self.environments}) != len(self.environments):
            raise ValueError("game-environment labels must be unique")
        return self


def generate_joint_matchup_scenarios(
    request: JointScenarioGenerationRequest | dict,
    *,
    now: datetime | None = None,
) -> dict:
    """Create complete weighted joint outcomes for both starting lineups."""
    payload = JointScenarioGenerationRequest.model_validate(request)
    checked_at = now or datetime.now(UTC)
    if checked_at.tzinfo is None or checked_at.utcoffset() is None:
        raise ValueError("generation clock must include a timezone")
    checked_at = checked_at.astimezone(UTC)
    if checked_at < payload.issued_at or checked_at >= payload.lock_at:
        raise ValueError("joint scenarios must be generated before lineup lock")

    all_ids = {
        assignment.player_id
        for lineup in (payload.user_lineup, payload.opponent_lineup)
        for assignments in lineup.values()
        for assignment in assignments
    }
    if not all_ids:
        raise ValueError("both complete starting lineups are required")
    for environment in payload.environments:
        distribution_ids = (
            set(environment.joint_outcome_samples[0])
            if environment.joint_outcome_samples
            else set(environment.player_outcomes)
        )
        if distribution_ids != all_ids:
            raise ValueError(
                f"environment {environment.label} must include exactly every player in both lineups"
            )
        if environment.retrieved_at > checked_at or checked_at - environment.retrieved_at > timedelta(hours=6):
            raise ValueError(f"environment {environment.label} is stale or future-dated")

    rng = random.Random(payload.random_seed)
    scenarios = []
    provenance = {}
    for environment in payload.environments:
        for sample_index in range(payload.samples_per_environment):
            label = f"{environment.label}:{sample_index + 1:04d}"
            if environment.joint_outcome_samples:
                # Sample a complete row so observed teammate/opponent dependence survives.
                points = {
                    player_id: float(value)
                    for player_id, value in rng.choice(environment.joint_outcome_samples).items()
                }
            else:
                # Compatibility fallback; this does not preserve residual covariance.
                points = {
                    player_id: float(rng.choice(outcomes))
                    for player_id, outcomes in sorted(environment.player_outcomes.items())
                }
            scenarios.append(JointMatchupScenario(
                label=label,
                probability=environment.probability / payload.samples_per_environment,
                player_points=points,
            ))
            provenance[label] = {
                "source": environment.source,
                "source_record_id": environment.source_record_id,
                "model_version": environment.model_version,
                "retrieved_at": environment.retrieved_at,
                "confidence": environment.confidence,
            }

    matchup = MatchupScenarioInput(
        league_id=payload.league_id,
        league_configuration_hash=payload.league_configuration_hash,
        league_truth_verified=True,
        scoring_format=payload.scoring_format,
        slot_counts=payload.slot_counts,
        user_lineup=payload.user_lineup,
        opponent_lineup=payload.opponent_lineup,
        scenarios=scenarios,
        lock_at=payload.lock_at,
        event_cutoff_at=payload.event_cutoff_at,
        issued_at=payload.issued_at,
    )
    return {
        "matchup": matchup,
        "scenario_provenance": provenance,
        "generation": {
            "model_version": "dna-joint-scenario-generator-v2",
            "scenario_count": len(scenarios),
            "environment_count": len(payload.environments),
            "samples_per_environment": payload.samples_per_environment,
            "random_seed": payload.random_seed,
            "dependence_assumption": (
                "empirical_joint_player_outcomes"
                if all(item.joint_outcome_samples for item in payload.environments)
                else "mixed_joint_and_independent_player_outcomes"
                if any(item.joint_outcome_samples for item in payload.environments)
                else "conditional_independence_with_shared_environment_regimes"
            ),
            "joint_environment_count": sum(bool(item.joint_outcome_samples) for item in payload.environments),
            "independent_environment_count": sum(not bool(item.joint_outcome_samples) for item in payload.environments),
            "calibrated": False,
            "limitations": [
                "Joint samples preserve dependence only to the extent it is represented in the upstream rows.",
                "Independent fallback environments do not preserve cross-player residual covariance.",
                "Environment probabilities and player outcome samples must be supplied by verified upstream models.",
                "Generated frequencies are Monte Carlo estimates, not validated win odds.",
                "Representative, point-in-time historical joint samples and chronological calibration are required before production odds.",
            ],
        },
    }
