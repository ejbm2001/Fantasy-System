"""Trusted database-backed scenario-weighted start/sit orchestration.

The authenticated API layer must pass owner_id from its verified identity claim, never
from request JSON. This service derives league truth and roster eligibility from stored
records, then loads projections and football evidence from the authorized evidence store.
"""

from datetime import UTC, datetime, timedelta

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import LeagueProfileRow
from app.services.decision_engine import PlayerProjection, ScoringFormat
from app.services.projection_evidence import load_verified_player_projection
from app.services.roster_eligibility import (
    evaluate_lineup_eligibility,
    is_lineup_slot_configured,
)
from app.services.scenario_engine import (
    ScenarioDecisionInput,
    analyze_scenarios,
    build_projection_uncertainty_scenarios,
)
from app.services.scenario_evidence import load_candidate_evidence_for_player

LEAGUE_PROFILE_MAX_AGE = timedelta(days=7)


class PersistedScenarioStartSitInput(BaseModel):
    """Only decision identifiers and timing; no trusted flags, projections or evidence."""

    model_config = ConfigDict(extra="forbid")

    owner_id: str = Field(min_length=1, max_length=160)
    provider: str = Field(min_length=1, max_length=40)
    league_id: str = Field(min_length=1, max_length=160)
    season: int = Field(ge=2000, le=2100)
    week: int = Field(ge=1, le=30)
    season_type: str = Field(pattern=r"^(REG|POST)$")
    lineup_slot: str = Field(min_length=1, max_length=12)
    recommended_player_id: str = Field(min_length=1, max_length=160)
    alternative_player_id: str = Field(min_length=1, max_length=160)
    lock_at: datetime
    recommended_kickoff_at: datetime
    alternative_kickoff_at: datetime

    @classmethod
    def model_validate(cls, obj, **kwargs):
        validated = super().model_validate(obj, **kwargs)
        for field in ("lock_at", "recommended_kickoff_at", "alternative_kickoff_at"):
            value = getattr(validated, field)
            if value.tzinfo is None or value.utcoffset() is None:
                raise ValueError(f"{field} must include a timezone")
            setattr(validated, field, value.astimezone(UTC))
        if validated.recommended_player_id == validated.alternative_player_id:
            raise ValueError("the two candidates must be different players")
        return validated


def _profile_scoring_format(configuration: dict) -> ScoringFormat:
    """Read an explicit scoring format from the persisted league configuration."""
    value = configuration.get("scoring_format")
    if value is None:
        value = configuration.get("scoring_type")
    if not isinstance(value, str):
        raise ValueError("verified league configuration lacks an explicit scoring format")
    try:
        return ScoringFormat(value.strip().lower())
    except ValueError as exc:
        raise ValueError("persisted league scoring format is unsupported") from exc


def _require_current_profile(profile: LeagueProfileRow, *, now: datetime) -> None:
    if profile.verification_state != "verified":
        raise ValueError("league truth is not verified; recommendation is blocked")
    if not profile.provider_user_id:
        raise ValueError("league profile lacks a verified provider account identity")
    retrieved = profile.retrieved_at
    if retrieved.tzinfo is None or retrieved.utcoffset() is None:
        retrieved = retrieved.replace(tzinfo=UTC)
    age = now - retrieved.astimezone(UTC)
    if age < timedelta(0) or age > LEAGUE_PROFILE_MAX_AGE:
        raise ValueError("league truth is stale or future-dated")


def evaluate_persisted_scenario_start_sit(
    session: Session,
    request: PersistedScenarioStartSitInput | dict,
    *,
    now: datetime | None = None,
) -> dict:
    """Generate a scenario-weighted comparison from trusted persisted league/player data.

    This function deliberately does not accept caller-supplied projections, usage,
    opponent metrics, availability, eligibility booleans, gate booleans or scenarios.
    Projection standard deviations are required; no uncertainty is fabricated.
    """
    validated = PersistedScenarioStartSitInput.model_validate(request)
    checked_at = now or datetime.now(UTC)
    if checked_at.tzinfo is None or checked_at.utcoffset() is None:
        raise ValueError("now must include a timezone")
    checked_at = checked_at.astimezone(UTC)

    profile = session.scalar(
        select(LeagueProfileRow).where(
            LeagueProfileRow.owner_id == validated.owner_id,
            LeagueProfileRow.provider == validated.provider.strip().lower(),
            LeagueProfileRow.provider_league_id == validated.league_id,
            LeagueProfileRow.season == validated.season,
        )
    )
    if profile is None:
        raise ValueError("league profile not found in authenticated owner scope")
    _require_current_profile(profile, now=checked_at)
    scoring_format = _profile_scoring_format(profile.configuration)
    if not is_lineup_slot_configured(profile.configuration, validated.lineup_slot):
        raise ValueError("lineup slot is not present in verified league settings")

    eligibility = evaluate_lineup_eligibility(
        session,
        owner_id=validated.owner_id,
        provider=validated.provider,
        league_id=validated.league_id,
        season=validated.season,
        player_ids=[validated.recommended_player_id, validated.alternative_player_id],
        lineup_slot=validated.lineup_slot,
        now=checked_at,
    )
    blocked = {
        player_id: result["reasons"]
        for player_id, result in eligibility.items()
        if result["status"] != "allow"
    }
    if blocked:
        raise ValueError(f"server-verified roster eligibility blocked candidates: {blocked}")

    projections: dict[str, PlayerProjection] = {}
    candidate_evidence = []
    for player_id in (validated.recommended_player_id, validated.alternative_player_id):
        projections[player_id] = load_verified_player_projection(
            session,
            player_id=player_id,
            season=validated.season,
            week=validated.week,
            season_type=validated.season_type,
            scoring_format=scoring_format,
            now=checked_at,
        )
        candidate_evidence.append(
            load_candidate_evidence_for_player(session, player_id=player_id, now=checked_at)
        )

    recommended = projections[validated.recommended_player_id]
    alternative = projections[validated.alternative_player_id]
    if recommended.standard_deviation is None or alternative.standard_deviation is None:
        raise ValueError(
            "scenario analysis requires verified projection uncertainty for both candidates"
        )
    pair_scenarios = build_projection_uncertainty_scenarios(
        recommended_player_id=recommended.player_id,
        recommended_points=recommended.projected_points,
        recommended_standard_deviation=recommended.standard_deviation,
        alternative_player_id=alternative.player_id,
        alternative_points=alternative.projected_points,
        alternative_standard_deviation=alternative.standard_deviation,
    )

    decision = ScenarioDecisionInput(
        league_id=profile.provider_league_id,
        league_configuration_hash=profile.configuration_hash,
        league_truth_verified=True,
        league_truth_retrieved_at=profile.retrieved_at,
        scoring_format=scoring_format.value,
        lineup_slot=validated.lineup_slot,
        recommended_player_id=recommended.player_id,
        alternative_player_id=alternative.player_id,
        recommended_eligibility_verified=True,
        alternative_eligibility_verified=True,
        evidence_gate_passed=True,
        candidate_evidence=candidate_evidence,
        pair_scenarios=pair_scenarios,
        lock_at=validated.lock_at,
        recommended_kickoff_at=validated.recommended_kickoff_at,
        alternative_kickoff_at=validated.alternative_kickoff_at,
    )
    result = analyze_scenarios(decision, now=checked_at)
    result["input_provenance"] = {
        "league_profile_id": profile.id,
        "league_retrieved_at": profile.retrieved_at.isoformat(),
        "projection_source": "authorized_persisted_evidence",
        "projections": {
            player_id: {
                "provider": projection.source,
                "provider_record_id": projection.source_record_id,
                "retrieved_at": projection.retrieved_at.isoformat(),
                "projected_points": projection.projected_points,
                "standard_deviation": projection.standard_deviation,
            }
            for player_id, projection in projections.items()
        },
        "scenario_evidence": {
            item.player_id: {
                "usage": {
                    "provider": item.usage.source,
                    "record_id": item.usage.source_record_id,
                    "retrieved_at": item.usage.retrieved_at.isoformat(),
                },
                "availability": {
                    "provider": item.availability.source,
                    "record_id": item.availability.source_record_id,
                    "retrieved_at": item.availability.retrieved_at.isoformat(),
                },
                "opponent_defense": {
                    "provider": item.opponent.source,
                    "record_id": item.opponent.source_record_id,
                    "retrieved_at": item.opponent.retrieved_at.isoformat(),
                },
            }
            for item in candidate_evidence
        },
        "roster_eligibility": eligibility,
    }
    result["probability_basis"] = "uncalibrated_independent_projection_envelope"
    result["is_team_win_probability"] = False
    result["limitations"].append(
        "Player head-to-head scenario probabilities use an uncalibrated independent "
        "two-point projection envelope; lineup-level team win probability is not inferred."
    )
    return result
