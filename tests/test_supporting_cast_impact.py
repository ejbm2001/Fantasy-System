from datetime import UTC, datetime, timedelta

import pytest

from app.services.supporting_cast_impact import (
    Availability,
    EvidenceState,
    TeammateEvidence,
    assess_supporting_cast,
)

NOW = datetime(2026, 12, 22, 12, tzinfo=UTC)


def teammate(player_id="wr-1", availability=Availability.OUT, **overrides):
    values = dict(
        player_id=player_id,
        position="WR",
        availability=availability,
        evidence_state=EvidenceState.VERIFIED,
        retrieved_at=NOW - timedelta(hours=1),
        source="provider:test",
        dependency_weight=0.8,
        replacement_quality=0.2,
    )
    values.update(overrides)
    return TeammateEvidence(**values)


def test_out_high_dependency_and_weak_replacement_creates_high_risk():
    result = assess_supporting_cast([teammate()], as_of=NOW)
    assert result.risk_score == 0.64
    assert result.risk_band == "high"
    assert result.verified_inputs == 1
    assert result.projection_adjustment_points is None


def test_strong_replacement_reduces_dependency_risk():
    result = assess_supporting_cast(
        [teammate(replacement_quality=0.9)], as_of=NOW
    )
    assert result.risk_score == 0.08
    assert result.risk_band == "low"


def test_not_reported_is_unknown_not_healthy():
    result = assess_supporting_cast(
        [teammate(availability=Availability.NOT_REPORTED,
                  evidence_state=EvidenceState.NOT_REPORTED)],
        as_of=NOW,
    )
    assert result.risk_score == 0
    assert result.unknown_inputs == 1
    assert "not established" in result.explanation[0]


def test_stale_and_inferred_statuses_are_not_scored():
    result = assess_supporting_cast(
        [
            teammate("stale", retrieved_at=NOW - timedelta(hours=40)),
            teammate("inferred", evidence_state=EvidenceState.INFERRED),
        ],
        as_of=NOW,
    )
    assert result.risk_score == 0
    assert result.stale_inputs == 1
    assert result.inferred_inputs == 1


def test_conflicted_status_is_excluded():
    result = assess_supporting_cast(
        [teammate(evidence_state=EvidenceState.CONFLICTED)], as_of=NOW
    )
    assert result.unknown_inputs == 1
    assert result.risk_score == 0


def test_future_dated_evidence_is_excluded():
    result = assess_supporting_cast(
        [teammate(retrieved_at=NOW + timedelta(minutes=1))], as_of=NOW
    )
    assert result.unknown_inputs == 1
    assert result.risk_score == 0


def test_duplicate_players_and_bad_weights_fail_closed():
    with pytest.raises(ValueError, match="unique"):
        assess_supporting_cast(
            [teammate(), teammate()], as_of=NOW
        )
    with pytest.raises(ValueError, match="dependency_weight"):
        assess_supporting_cast(
            [teammate(dependency_weight=1.1)], as_of=NOW
        )


def test_naive_timestamps_are_rejected():
    with pytest.raises(ValueError, match="timezone-aware"):
        assess_supporting_cast(
            [teammate(retrieved_at=datetime(2026, 12, 22, 11))], as_of=NOW
        )
