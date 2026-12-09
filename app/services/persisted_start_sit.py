"""Database-backed start/sit evaluation using only verified projection evidence."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.services.decision_engine import (
    ScoringFormat,
    StartSitComparisonInput,
    compare_start_sit,
)
from app.services.projection_evidence import load_verified_player_projection


class PersistedStartSitInput(BaseModel):
    """Decision context; player projections are deliberately absent from this request."""

    model_config = ConfigDict(extra="forbid")

    league_id: str = Field(min_length=1, max_length=160)
    league_configuration_hash: str = Field(pattern=r"^[a-fA-F0-9]{64}$")
    league_truth_verified: bool
    league_truth_retrieved_at: datetime
    season: int = Field(ge=2000, le=2100)
    week: int = Field(ge=1, le=30)
    season_type: str = Field(pattern=r"^(REG|POST)$")
    scoring_format: ScoringFormat
    lineup_slot: str = Field(min_length=1, max_length=12)
    recommended_player_id: str = Field(min_length=1, max_length=160)
    alternative_player_id: str = Field(min_length=1, max_length=160)
    recommended_eligibility_verified: bool
    alternative_eligibility_verified: bool
    decision_gate_passed: bool
    lock_at: datetime
    recommended_kickoff_at: datetime
    alternative_kickoff_at: datetime
    projection_correlation: float = Field(default=0.0, ge=-0.95, le=0.95)


def compare_persisted_start_sit(
    session: Session,
    request: PersistedStartSitInput | dict,
    *,
    now: datetime | None = None,
) -> dict:
    """Load both candidates from authorized evidence, then compare and expose provenance.

    No projected points, uncertainty, provider, or retrieval timestamp can be supplied
    by the caller. The evidence loader enforces crosswalk, source registry, verified
    state, freshness, player/week/season/scoring identity, and provider conflict checks.
    """
    validated = PersistedStartSitInput.model_validate(request)
    recommended = load_verified_player_projection(
        session,
        player_id=validated.recommended_player_id,
        season=validated.season,
        week=validated.week,
        season_type=validated.season_type,
        scoring_format=validated.scoring_format,
        now=now,
    )
    alternative = load_verified_player_projection(
        session,
        player_id=validated.alternative_player_id,
        season=validated.season,
        week=validated.week,
        season_type=validated.season_type,
        scoring_format=validated.scoring_format,
        now=now,
    )
    comparison = StartSitComparisonInput(
        league_id=validated.league_id,
        league_configuration_hash=validated.league_configuration_hash,
        league_truth_verified=validated.league_truth_verified,
        league_truth_retrieved_at=validated.league_truth_retrieved_at,
        scoring_format=validated.scoring_format,
        lineup_slot=validated.lineup_slot,
        recommended_candidate=recommended,
        alternative_candidate=alternative,
        recommended_eligibility_verified=validated.recommended_eligibility_verified,
        alternative_eligibility_verified=validated.alternative_eligibility_verified,
        decision_gate_passed=validated.decision_gate_passed,
        lock_at=validated.lock_at,
        recommended_kickoff_at=validated.recommended_kickoff_at,
        alternative_kickoff_at=validated.alternative_kickoff_at,
        projection_correlation=validated.projection_correlation,
    )
    result = compare_start_sit(comparison, now=now)
    result["projection_evidence"] = {
        "recommended": {
            "provider": recommended.source,
            "provider_record_id": recommended.source_record_id,
            "retrieved_at": recommended.retrieved_at.isoformat(),
        },
        "alternative": {
            "provider": alternative.source,
            "provider_record_id": alternative.source_record_id,
            "retrieved_at": alternative.retrieved_at.isoformat(),
        },
    }
    result["projection_source"] = "authorized_persisted_evidence"
    return result
