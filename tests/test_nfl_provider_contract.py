from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from app.services.nfl_provider_contract import (
    NFLProviderCapabilities,
    NormalizedNFLAvailability,
    NormalizedNFLGame,
    NormalizedNFLProjection,
    NormalizedNFLTransaction,
)


NOW = datetime(2026, 12, 17, 15, tzinfo=UTC)


def projection(**overrides):
    payload = {
        "canonical_player_id": "nfl:player:123",
        "provider_record_id": "projection:2026REG:16:123",
        "season": 2026,
        "season_type": "reg",
        "week": 16,
        "scoring_format": "ppr",
        "projected_points": "14.25",
        "published_at": datetime(2026, 12, 17, 12, tzinfo=UTC),
        "retrieved_at": NOW,
        "kickoff_at": datetime(2026, 12, 20, 18, tzinfo=UTC),
    }
    payload.update(overrides)
    return NormalizedNFLProjection.model_validate(payload)


def test_projection_normalizes_scope_and_timestamps():
    row = projection()
    assert row.season_type == "REG"
    assert row.scoring_format == "ppr"
    assert row.projected_points == 14.25
    assert row.retrieved_at == NOW


@pytest.mark.parametrize(
    "overrides",
    [
        {"week": 15},
        {"season_type": "PRE"},
        {"scoring_format": "points"},
        {"published_at": datetime(2026, 12, 17, 12)},
        {"retrieved_at": datetime(2026, 12, 17, 12)},
        {"projected_points": "-0.1"},
        {"projected_points": "NaN"},
        {"published_at": datetime(2026, 12, 17, 16, tzinfo=UTC)},
    ],
)
def test_projection_rejects_invalid_scope_or_provenance(overrides):
    with pytest.raises(ValidationError):
        projection(**overrides)


def test_final_game_requires_explicit_finality_and_scores():
    base = {
        "provider_game_id": "game-1",
        "season": 2026,
        "season_type": "REG",
        "week": 16,
        "home_team": "NE",
        "away_team": "NYJ",
        "kickoff_at": datetime(2026, 12, 20, 18, tzinfo=UTC),
        "status": "final",
        "home_score": 24,
        "away_score": 17,
    }
    with pytest.raises(ValidationError, match="final game requires"):
        NormalizedNFLGame.model_validate(base)
    game = NormalizedNFLGame.model_validate(
        {**base, "finality_verified_at": NOW}
    )
    assert game.status == "final"
    assert game.finality_verified_at == NOW


def test_non_final_game_cannot_claim_finality():
    with pytest.raises(ValidationError, match="non-final game"):
        NormalizedNFLGame.model_validate(
            {
                "provider_game_id": "game-2",
                "season": 2026,
                "season_type": "REG",
                "week": 16,
                "home_team": "NE",
                "away_team": "NYJ",
                "kickoff_at": datetime(2026, 12, 20, 18, tzinfo=UTC),
                "status": "in_progress",
                "finality_verified_at": NOW,
            }
        )


def test_capability_declaration_defaults_to_unverified_absence():
    caps = NFLProviderCapabilities(provider_key="candidate")
    assert not caps.supports_projections
    assert not caps.supports_final_status
    assert not caps.supports_corrections

def test_availability_contract_normalizes_status_and_timestamps():
    row = NormalizedNFLAvailability.model_validate(
        {
            "canonical_player_id": "nfl:player:123",
            "provider_record_id": "injury-2026-16-123",
            "status": " QUESTIONABLE ",
            "practice_status": "limited",
            "published_at": datetime(2026, 12, 17, 12, tzinfo=UTC),
            "retrieved_at": NOW,
            "expected_return_at": datetime(2026, 12, 24, 18, tzinfo=UTC),
        }
    )
    assert row.status == "questionable"
    assert row.practice_status == "LIMITED"
    assert row.retrieved_at == NOW


@pytest.mark.parametrize(
    "overrides",
    [
        {"status": "maybe"},
        {"practice_status": "PARTICIPATED"},
        {"published_at": datetime(2026, 12, 17, 12)},
        {"published_at": datetime(2026, 12, 17, 16, tzinfo=UTC)},
    ],
)
def test_availability_contract_rejects_invalid_status_or_provenance(overrides):
    payload = {
        "canonical_player_id": "nfl:player:123",
        "provider_record_id": "injury-1",
        "status": "questionable",
        "published_at": datetime(2026, 12, 17, 12, tzinfo=UTC),
        "retrieved_at": NOW,
    }
    payload.update(overrides)
    with pytest.raises(ValidationError):
        NormalizedNFLAvailability.model_validate(payload)


def test_transaction_contract_normalizes_completed_trade():
    row = NormalizedNFLTransaction.model_validate(
        {
            "canonical_player_id": "nfl:player:123",
            "provider_record_id": "transaction-1",
            "transaction_type": "TRADED",
            "state": "completed",
            "team_from": "KC",
            "team_to": "PIT",
            "occurred_at": datetime(2026, 12, 16, 18, tzinfo=UTC),
            "published_at": datetime(2026, 12, 17, 12, tzinfo=UTC),
            "retrieved_at": NOW,
        }
    )
    assert row.transaction_type == "traded"
    assert row.team_from == "KC"
    assert row.team_to == "PIT"


@pytest.mark.parametrize(
    "overrides",
    [
        {"transaction_type": "waiver_claim"},
        {"state": "confirmed-ish"},
        {"team_from": "NOT_A_TEAM"},
        {"occurred_at": datetime(2026, 12, 18, 12, tzinfo=UTC)},
        {"team_from": None, "team_to": None},
        {"transaction_type": "traded", "team_from": "KC", "team_to": "KC"},
    ],
)
def test_transaction_contract_rejects_invalid_event_or_provenance(overrides):
    payload = {
        "canonical_player_id": "nfl:player:123",
        "provider_record_id": "transaction-1",
        "transaction_type": "signed",
        "state": "reported",
        "team_from": None,
        "team_to": "PIT",
        "occurred_at": datetime(2026, 12, 16, 18, tzinfo=UTC),
        "published_at": datetime(2026, 12, 17, 12, tzinfo=UTC),
        "retrieved_at": NOW,
    }
    payload.update(overrides)
    with pytest.raises(ValidationError):
        NormalizedNFLTransaction.model_validate(payload)

