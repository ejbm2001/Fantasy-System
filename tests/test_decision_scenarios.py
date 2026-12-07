"""Deterministic cross-position and game-day scenario coverage for D.N.A.

All player IDs, projections and evidence in this module are synthetic. These tests
exercise decision logic only; they are not NFL forecasts or accuracy claims.
"""

from datetime import UTC, datetime, timedelta

import pytest

from app.services.decision_engine import (
    PlayerProjection,
    ScoringFormat,
    StartSitComparisonInput,
    compare_start_sit,
)
from app.services.decision_gate import GateStatus, evaluate_decision_safety
from app.services.integrity_firewall import EvidenceCategory, EvidenceRecord, EvidenceState

NOW = datetime(2026, 12, 7, 15, 0, tzinfo=UTC)


def candidate(player_id: str, points: float, *, spread: float = 4.0) -> PlayerProjection:
    return PlayerProjection(
        player_id=player_id,
        projected_points=points,
        standard_deviation=spread,
        source="synthetic-scenario",
        source_record_id=f"synthetic:{player_id}",
        retrieved_at=NOW - timedelta(minutes=5),
    )


def compare(slot: str, scoring: ScoringFormat = ScoringFormat.PPR, **overrides):
    values = {
        "league_id": "synthetic-league",
        "league_configuration_hash": "d" * 64,
        "league_truth_verified": True,
        "league_truth_retrieved_at": NOW - timedelta(hours=1),
        "scoring_format": scoring,
        "lineup_slot": slot,
        "recommended_candidate": candidate(f"{slot.lower()}-a", 18.0),
        "alternative_candidate": candidate(f"{slot.lower()}-b", 14.0),
        "recommended_eligibility_verified": True,
        "alternative_eligibility_verified": True,
        "decision_gate_passed": True,
        "lock_at": NOW + timedelta(hours=1),
        "recommended_kickoff_at": NOW + timedelta(hours=2),
        "alternative_kickoff_at": NOW + timedelta(hours=3),
    }
    values.update(overrides)
    return StartSitComparisonInput.model_validate(values)


@pytest.mark.parametrize("slot", ["QB", "RB", "WR", "TE", "K", "DST", "FLEX"])
def test_all_lineup_slot_types_produce_auditable_comparison(slot):
    result = compare_start_sit(compare(slot), now=NOW)
    assert result["lineup_slot"] == slot
    assert result["preferred_player_id"] == f"{slot.lower()}-a"
    assert result["expected_point_differential"] == 4.0
    assert result["is_team_win_probability"] is False
    assert result["probability_basis"] == "normal_approximation_uncalibrated"


@pytest.mark.parametrize("scoring", list(ScoringFormat))
def test_all_supported_scoring_modes_are_preserved_in_decision_record(scoring):
    result = compare_start_sit(compare("FLEX", scoring), now=NOW)
    assert result["scoring_format"] == scoring.value


def test_projection_correlation_changes_uncertainty_not_expected_edge():
    independent = compare_start_sit(compare("FLEX"), now=NOW)
    correlated = compare_start_sit(
        compare("FLEX", projection_correlation=0.8), now=NOW
    )
    assert correlated["expected_point_differential"] == independent["expected_point_differential"]
    assert correlated["differential_p10"] > independent["differential_p10"]
    assert correlated["probability_recommended_candidate_outscores_alternative"] > (
        independent["probability_recommended_candidate_outscores_alternative"]
    )


def test_kicker_gate_blocks_when_weather_evidence_is_missing():
    injury = EvidenceRecord(
        entity_type="player",
        entity_id="nfl:player:kicker-a",
        category=EvidenceCategory.INJURY,
        value="healthy",
        provider="synthetic",
        provider_record_id="injury-1",
        state=EvidenceState.VERIFIED,
        retrieved_at=NOW - timedelta(minutes=10),
    )
    result = evaluate_decision_safety(
        [injury],
        entity_type="player",
        entity_id="nfl:player:kicker-a",
        required_categories={EvidenceCategory.INJURY, EvidenceCategory.WEATHER},
        now=NOW,
    )
    assert result.status == GateStatus.BLOCK
    assert any("weather" in reason for reason in result.reasons)


def test_kicker_gate_allows_only_when_weather_and_health_are_current_and_verified():
    evidence = [
        EvidenceRecord(
            entity_type="player",
            entity_id="nfl:player:kicker-a",
            category=category,
            value=value,
            provider="synthetic",
            provider_record_id=record_id,
            state=EvidenceState.VERIFIED,
            retrieved_at=NOW - timedelta(minutes=10),
        )
        for category, value, record_id in (
            (EvidenceCategory.INJURY, "healthy", "injury-1"),
            (EvidenceCategory.WEATHER, "wind_8mph_no_precipitation", "weather-1"),
        )
    ]
    result = evaluate_decision_safety(
        evidence,
        entity_type="player",
        entity_id="nfl:player:kicker-a",
        required_categories={EvidenceCategory.INJURY, EvidenceCategory.WEATHER},
        now=NOW,
    )
    assert result.status == GateStatus.ALLOW


def test_defense_gate_blocks_when_opponent_context_is_not_verified():
    evidence = [
        EvidenceRecord(
            entity_type="defense",
            entity_id="nfl:team:defense-a",
            category=EvidenceCategory.GAME_STATUS,
            value="scheduled",
            provider="synthetic",
            provider_record_id="game-1",
            state=EvidenceState.VERIFIED,
            retrieved_at=NOW - timedelta(minutes=10),
        )
    ]
    result = evaluate_decision_safety(
        evidence,
        entity_type="defense",
        entity_id="nfl:team:defense-a",
        required_categories={EvidenceCategory.GAME_STATUS, EvidenceCategory.WEATHER},
        now=NOW,
    )
    assert result.status == GateStatus.BLOCK
    assert any("weather" in reason for reason in result.reasons)
