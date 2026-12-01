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
        team_abbreviation=" kc ",
        status=EvidenceStatus.VERIFIED,
        retrieved_at=datetime(2026, 12, 1, 12, 0, tzinfo=UTC),
    )
    assert evidence.player_name == "Example Player"
    assert evidence.team_abbreviation == "KC"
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


def test_player_identity_rejects_unknown_fields() -> None:
    with pytest.raises(ValidationError):
        PlayerIdentityEvidence(
            provider="test-provider",
            provider_player_id="player-123",
            player_name="Example Player",
            status=EvidenceStatus.UNKNOWN,
            retrieved_at=datetime(2026, 12, 1, 12, 0, tzinfo=UTC),
            unreviewed_field="must-not-be-ignored",
        )


def test_freshness_window_is_explicit_and_deterministic() -> None:
    now = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
    assert evidence_is_fresh(now - timedelta(hours=2), now=now)
    assert not evidence_is_fresh(now - timedelta(hours=25), now=now)
    assert not evidence_is_fresh(now + timedelta(minutes=1), now=now)


def test_freshness_rejects_negative_policy_window() -> None:
    now = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
    with pytest.raises(ValueError, match="max_age must not be negative"):
        evidence_is_fresh(now, now=now, max_age=timedelta(minutes=-1))


def test_freshness_rejects_naive_comparison_time() -> None:
    retrieved_at = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
    with pytest.raises(ValueError, match="now must include a timezone"):
        evidence_is_fresh(retrieved_at, now=datetime(2026, 12, 1, 12, 0))
