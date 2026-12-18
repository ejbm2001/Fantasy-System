from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from app.services.nfl_provider_contract import (
    NFLProviderCapabilities,
    NormalizedNFLGame,
    NormalizedNFLProjection,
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
