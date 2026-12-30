"""Hindsight-safe counterfactual regret for verified, feasible fantasy decisions."""
from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from math import isfinite

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


def _aware(value: datetime, field: str) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{field} must include a timezone")
    return value.astimezone(UTC)


class CounterfactualAlternative(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    player_id: str = Field(min_length=1, max_length=160)
    projected_points: float
    actual_points: float
    projection_source_record_id: str = Field(min_length=1, max_length=160)
    projection_retrieved_at: datetime
    actual_source_record_id: str = Field(min_length=1, max_length=160)
    actual_source: str = Field(min_length=1, max_length=160)
    actual_retrieved_at: datetime
    selected: bool = False

    @field_validator("projected_points", "actual_points")
    @classmethod
    def finite_points(cls, value: float) -> float:
        if not isfinite(float(value)):
            raise ValueError("counterfactual points must be finite")
        return float(value)

    @field_validator("projection_retrieved_at", "actual_retrieved_at")
    @classmethod
    def aware_timestamps(cls, value: datetime) -> datetime:
        return _aware(value, "counterfactual evidence timestamp")


class CounterfactualDecision(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    decision_key: str = Field(min_length=1, max_length=200)
    owner_id: str = Field(min_length=1, max_length=160)
    league_id: str = Field(min_length=1, max_length=160)
    season: int = Field(ge=2000, le=2100)
    week: int = Field(ge=1, le=22)
    scoring_configuration_hash: str = Field(pattern=r"^[a-fA-F0-9]{64}$")
    model_version: str = Field(min_length=1, max_length=80)
    lineup_slot: str = Field(min_length=1, max_length=40)
    issued_at: datetime
    lock_at: datetime
    event_cutoff_at: datetime
    alternatives: list[CounterfactualAlternative] = Field(min_length=2, max_length=100)

    @field_validator("issued_at", "lock_at", "event_cutoff_at")
    @classmethod
    def aware_decision_times(cls, value: datetime) -> datetime:
        return _aware(value, "decision timestamp")

    @model_validator(mode="after")
    def validate_decision_scope(self):
        if not self.issued_at < self.lock_at <= self.event_cutoff_at:
            raise ValueError("decision issue, lineup lock and event cutoff are inconsistent")
        ids = [item.player_id for item in self.alternatives]
        if len(ids) != len(set(ids)):
            raise ValueError("counterfactual alternatives must have unique player IDs")
        if sum(item.selected for item in self.alternatives) != 1:
            raise ValueError("exactly one alternative must be the recorded selection")
        if any(item.projection_retrieved_at > self.issued_at for item in self.alternatives):
            raise ValueError("projection evidence must predate the original decision")
        return self


def evaluate_counterfactual_regret(
    decision: CounterfactualDecision | dict,
    *,
    verified_feasible_player_ids: frozenset[str],
    verified_feasibility_scope: Mapping,
    verified_projection_claims: Mapping[str, Mapping],
    verified_actual_claims: Mapping[str, Mapping],
    now: datetime,
    max_projection_age: timedelta = timedelta(hours=6),
) -> dict:
    """Compare the chosen player with verified feasible alternatives after results resolve.

    The two verified-ID sets must come from the trusted League Truth/source-claim
    verification layer, not from client-provided booleans or this function's caller UI.
    """
    payload = CounterfactualDecision.model_validate(decision)
    checked_at = _aware(now, "evaluation time")
    if checked_at < payload.event_cutoff_at:
        raise ValueError("counterfactual regret cannot be scored before the event cutoff")
    if max_projection_age <= timedelta(0):
        raise ValueError("max_projection_age must be positive")

    alternatives = payload.alternatives
    expected_scope = {
        "owner_id": payload.owner_id,
        "league_id": payload.league_id,
        "season": payload.season,
        "week": payload.week,
        "scoring_configuration_hash": payload.scoring_configuration_hash.lower(),
        "lineup_slot": payload.lineup_slot.upper(),
    }
    if dict(verified_feasibility_scope) != expected_scope:
        raise PermissionError("verified feasible-player scope does not match the original decision")
    player_ids = {item.player_id for item in alternatives}
    if not player_ids.issubset(verified_feasible_player_ids):
        raise PermissionError("counterfactual set contains a player not verified feasible at decision time")

    for item in alternatives:
        if item.projection_retrieved_at > payload.issued_at:
            raise ValueError("projection evidence postdates the original decision")
        if payload.issued_at - item.projection_retrieved_at > max_projection_age:
            raise ValueError("projection evidence was stale at the original decision")
        if item.actual_retrieved_at < payload.event_cutoff_at:
            raise ValueError("actual fantasy result was retrieved before the event cutoff")
        if item.actual_retrieved_at > checked_at:
            raise ValueError("actual fantasy result is future-dated")
        projection_claim = verified_projection_claims.get(item.projection_source_record_id)
        if projection_claim is None:
            raise PermissionError("projection evidence does not resolve to a verified source claim")
        expected_projection = {
            **expected_scope,
            "player_id": item.player_id,
            "model_version": payload.model_version,
            "projected_points": item.projected_points,
            "retrieved_at": item.projection_retrieved_at,
        }
        if any(projection_claim.get(key) != value for key, value in expected_projection.items()):
            raise PermissionError("projection source claim does not match decision scope or value")
        actual_claim = verified_actual_claims.get(item.actual_source_record_id)
        if actual_claim is None:
            raise PermissionError("actual result does not resolve to one of the verified result claims")
        expected_actual = {
            "league_id": payload.league_id,
            "season": payload.season,
            "week": payload.week,
            "scoring_configuration_hash": payload.scoring_configuration_hash.lower(),
            "player_id": item.player_id,
            "actual_points": item.actual_points,
            "actual_source": item.actual_source,
            "retrieved_at": item.actual_retrieved_at,
        }
        if any(actual_claim.get(key) != value for key, value in expected_actual.items()):
            raise PermissionError("actual result claim does not match player, league scoring, or value")

    selected = next(item for item in alternatives if item.selected)
    best_actual = sorted(alternatives, key=lambda item: (-item.actual_points, item.player_id))[0]
    best_projected = sorted(alternatives, key=lambda item: (-item.projected_points, item.player_id))[0]
    actual_rank = 1 + sum(
        item.actual_points > selected.actual_points for item in alternatives
    )
    return {
        "decision_key": payload.decision_key,
        "scope": {
            "owner_id": payload.owner_id,
            "league_id": payload.league_id,
            "season": payload.season,
            "week": payload.week,
            "scoring_configuration_hash": payload.scoring_configuration_hash.lower(),
            "model_version": payload.model_version,
            "lineup_slot": payload.lineup_slot.upper(),
        },
        "selected_player_id": selected.player_id,
        "best_actual_player_id": best_actual.player_id,
        "best_projected_player_id": best_projected.player_id,
        "selected_projected_points": selected.projected_points,
        "selected_actual_points": selected.actual_points,
        "best_actual_points": best_actual.actual_points,
        "actual_regret_points": round(
            max(0.0, best_actual.actual_points - selected.actual_points), 4
        ),
        "projected_regret_points": round(
            max(0.0, best_projected.projected_points - selected.projected_points), 4
        ),
        "selected_actual_rank": actual_rank,
        "alternative_count": len(alternatives),
        "decision_was_optimal_in_hindsight": selected.player_id == best_actual.player_id,
        "projection_top_choice_was_actual_best": best_projected.player_id == best_actual.player_id,
        "evaluation_type": "feasible_alternatives_only_hindsight_audit",
        "limitations": [
            "This is a hindsight audit, not proof that the selected outcome was knowable at decision time.",
            "Only the supplied verified feasible alternatives are compared; omitted alternatives are outside scope.",
            "Actual outcomes must use the exact recorded league scoring configuration.",
            "This metric does not by itself authorize model retraining or probability adjustment.",
        ],
    }
