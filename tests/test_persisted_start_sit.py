from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.db.base import Base
from app.db.models import EvidenceRow, PlayerCrosswalkRow, SourceGovernanceRow, SourceRegistryRow
from app.services.persisted_start_sit import (
    PersistedStartSitInput,
    compare_persisted_start_sit,
)

NOW = datetime(2026, 12, 7, 15, 0, tzinfo=UTC)


@pytest.fixture
def session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add(
            SourceRegistryRow(
                provider_key="sportsdataio",
                display_name="SportsDataIO",
                source_type="commercial_api",
                supported_categories=["projection"],
                authority_notes="",
                enabled=True,
            )
        )
        db.add(SourceGovernanceRow(
            provider_key="sportsdataio", trust_tier="primary_authorized",
            license_status="confirmed", timestamp_semantics="source_observed_at",
            supported_entity_types=["player"], freshness_seconds={"projection": 21600},
            policy_version="test-v1", reviewed_by="test-operator",
            review_reference="test://source-approval",
            reviewed_at=NOW - timedelta(days=1), active=True,
        ))
        for canonical, provider_id in (("player-a", "provider-a"), ("player-b", "provider-b")):
            db.add(
                PlayerCrosswalkRow(
                    provider="sportsdataio",
                    provider_player_id=provider_id,
                    canonical_player_id=canonical,
                )
            )
            payload = {
                "player_id": canonical,
                "season": 2026,
                "season_type": "REG",
                "week": 14,
                "scoring_format": "ppr",
                "projected_points": 16.0 if canonical == "player-a" else 12.0,
                "standard_deviation": 4.0,
            }
            db.add(
                EvidenceRow(
                    entity_type="player",
                    entity_id=canonical,
                    category="projection",
                    value=__import__("json").dumps(payload),
                    provider="sportsdataio",
                    provider_record_id=f"projection:2026REG:14:provider-{canonical[-1]}",
                    state="verified",
                    retrieved_at=NOW - timedelta(minutes=10),
                    observed_at=NOW - timedelta(minutes=11),
                    source_url="https://provider.example/projections",
                    payload_sha256="a" * 64,
                )
            )
        db.flush()
        yield db
    engine.dispose()


def request(**overrides):
    values = {
        "league_id": "131831",
        "league_configuration_hash": "a" * 64,
        "league_truth_verified": True,
        "league_truth_retrieved_at": NOW - timedelta(hours=1),
        "season": 2026,
        "week": 14,
        "season_type": "REG",
        "scoring_format": "ppr",
        "lineup_slot": "FLEX",
        "recommended_player_id": "player-a",
        "alternative_player_id": "player-b",
        "recommended_eligibility_verified": True,
        "alternative_eligibility_verified": True,
        "decision_gate_passed": True,
        "lock_at": NOW + timedelta(hours=1),
        "recommended_kickoff_at": NOW + timedelta(hours=2),
        "alternative_kickoff_at": NOW + timedelta(hours=3),
    }
    values.update(overrides)
    return PersistedStartSitInput.model_validate(values)


def test_start_sit_loads_both_projections_from_persisted_evidence(session):
    result = compare_persisted_start_sit(session, request(), now=NOW)
    assert result["preferred_player_id"] == "player-a"
    assert result["expected_point_differential"] == 4.0
    assert result["projection_source"] == "authorized_persisted_evidence"
    assert result["projection_evidence"]["recommended"]["provider"] == "sportsdataio"
    assert result["projection_evidence"]["alternative"]["provider_record_id"].endswith("provider-b")


def test_missing_candidate_projection_fails_closed(session):
    session.query(EvidenceRow).filter(EvidenceRow.entity_id == "player-b").delete()
    with pytest.raises(ValueError, match="no current, verified, authorized projection"):
        compare_persisted_start_sit(session, request(), now=NOW)


def test_caller_cannot_inject_projection_points_or_provenance():
    with pytest.raises(ValueError, match="Extra inputs are not permitted"):
        request(recommended_projected_points=99.0)


def test_scoring_format_must_match_persisted_evidence(session):
    with pytest.raises(ValueError, match="scoring format"):
        compare_persisted_start_sit(
            session,
            request(scoring_format="half_ppr"),
            now=NOW,
        )
