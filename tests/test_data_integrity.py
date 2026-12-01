from datetime import UTC, datetime, timedelta

import pytest
from pydantic import ValidationError

from app.services.data_integrity import (
    EvidenceStatus,
    PlayerIdentityEvidence,
    evidence_is_fresh,
)


def test_player_identity_requires_source_and_timezone() -> None:
    evidence = PlayerIdentityEvidence(
        provider="test-provider",
        provider_player_id="player-123",
        player_name="Example Player",
        team_abbreviation="KC",
        status=EvidenceStatus.VERIFIED,
        retrieved_at=datetime(2026, 12, 1, 12, 0, tzinfo=UTC),
    )
    assert evidence.player_name == "Example Player"
    assert evidence.retrieved_at.tzinfo is not None


def test_player_identity_rejects_naive_timestamp() -> None:
    with pytest.raises(ValidationError):
        PlayerIdentityEvidence(
            provider="test-provider",
            provider_player_id="player-123",
            player_name="Example Player",
            status=EvidenceStatus.UNKNOWN,
            retrieved_at=datetime(2026, 12, 1, 12, 0),
        )


def test_freshness_window_is_explicit_and_deterministic() -> None:
    now = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
    assert evidence_is_fresh(now - timedelta(hours=2), now=now)
    assert not evidence_is_fresh(now - timedelta(hours=25), now=now)
    assert not evidence_is_fresh(now + timedelta(minutes=1), now=now)
