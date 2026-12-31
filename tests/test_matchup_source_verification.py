import hashlib
import json
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.db.base import Base
from app.db.models import SourceClaimRow, SourceRegistryRow
from app.services.joint_scenario_generator import (
    GameEnvironmentDistribution,
    JointScenarioGenerationRequest,
)
from app.services.matchup_source_verification import verify_joint_environment_claims

NOW = datetime(2026, 12, 29, 18, tzinfo=UTC)
SUBJECT = "123:8:2026:w16"


@pytest.fixture
def session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        yield db
    engine.dispose()


def setup_claim(session, *, digest_override=None, subject_id=SUBJECT):
    outcomes = {"p1": [10.0, 15.0], "p2": [8.0, 12.0]}
    digest = hashlib.sha256(
        json.dumps(outcomes, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    ).hexdigest()
    session.add(SourceRegistryRow(
        provider_key="distribution-model",
        display_name="Distribution Model",
        source_type="model",
        supported_categories=["joint_scenario_distribution"],
        authority_notes="Registered model",
        enabled=True,
    ))
    captured = NOW - timedelta(minutes=5)
    session.add(SourceClaimRow(
        id="distribution-claim",
        fingerprint="d" * 64,
        source_key="distribution-model",
        publisher_name="Distribution Model",
        publisher_url="https://example.invalid/model",
        subject_type="league_matchup",
        subject_id=subject_id,
        claim_type="joint_scenario_distribution",
        evidence_class="projection",
        claim_text="Joint environment distribution",
        published_at=captured,
        captured_at=captured,
        metadata_json={
            "model_version": "joint-v1",
            "confidence": 0.85,
            "environment_probability": 1.0,
            "distribution_sha256": digest_override or digest,
        },
    ))
    session.flush()
    environment = GameEnvironmentDistribution(
        label="neutral",
        probability=1.0,
        player_outcomes=outcomes,
        source="distribution-model",
        source_record_id="distribution-claim",
        model_version="joint-v1",
        retrieved_at=captured,
        confidence=0.85,
    )
    request = JointScenarioGenerationRequest(
        league_id="123",
        league_configuration_hash="a" * 64,
        scoring_format="standard",
        slot_counts={"QB": 1, "WR": 1},
        user_lineup={
            "QB": [{"player_id": "p1", "eligible_slots": ["QB"], "eligibility_verified": True}],
            "WR": [{"player_id": "p2", "eligible_slots": ["WR"], "eligibility_verified": True}],
        },
        opponent_lineup={
            "QB": [{"player_id": "p3", "eligible_slots": ["QB"], "eligibility_verified": True}],
            "WR": [{"player_id": "p4", "eligible_slots": ["WR"], "eligibility_verified": True}],
        },
        issued_at=NOW - timedelta(minutes=1),
        lock_at=NOW + timedelta(hours=1),
        event_cutoff_at=NOW + timedelta(hours=3),
        environments=[environment.model_copy(update={
            "player_outcomes": {**outcomes, "p3": [12.0, 18.0], "p4": [7.0, 11.0]}
        })],
        samples_per_environment=10,
    )
    # Recompute claim digest for all four player distributions.
    final_outcomes = request.environments[0].player_outcomes
    final_digest = hashlib.sha256(
        json.dumps(final_outcomes, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    ).hexdigest()
    claim = session.get(SourceClaimRow, "distribution-claim")
    claim.metadata_json = {
        **claim.metadata_json,
        "distribution_sha256": digest_override or final_digest,
    }
    return request


def test_registered_joint_environment_claim_is_accepted(session):
    request = setup_claim(session)
    rows = verify_joint_environment_claims(
        session, request, matchup_subject_id=SUBJECT, now=NOW
    )
    assert len(rows) == 1
    assert rows[0]["model_version"] == "joint-v1"


def test_unregistered_or_wrong_matchup_claim_is_rejected(session):
    request = setup_claim(session, subject_id="other-matchup")
    with pytest.raises(PermissionError, match="registered matchup projection"):
        verify_joint_environment_claims(
            session, request, matchup_subject_id=SUBJECT, now=NOW
        )


def test_tampered_player_distribution_is_rejected(session):
    request = setup_claim(session)
    changed = request.environments[0].model_copy(
        update={"player_outcomes": {**request.environments[0].player_outcomes, "p1": [1.0, 2.0]}}
    )
    invalid = request.model_copy(update={"environments": [changed]})
    with pytest.raises(PermissionError, match="distribution does not match"):
        verify_joint_environment_claims(
            session, invalid, matchup_subject_id=SUBJECT, now=NOW
        )


def test_disabled_distribution_source_is_rejected(session):
    request = setup_claim(session)
    registry = session.query(SourceRegistryRow).filter_by(
        provider_key="distribution-model"
    ).one()
    registry.enabled = False
    with pytest.raises(PermissionError, match="source is not enabled"):
        verify_joint_environment_claims(
            session, request, matchup_subject_id=SUBJECT, now=NOW
        )



def test_empirical_joint_samples_require_and_verify_their_own_digest(session):
    request = setup_claim(session)
    rows = [
        {"p1": -2.0, "p2": 10.0, "p3": 18.0, "p4": -1.0},
        {"p1": 20.0, "p2": -3.0, "p3": -2.0, "p4": 15.0},
    ]
    environment = request.environments[0].model_copy(update={
        "player_outcomes": {},
        "joint_outcome_samples": rows,
    })
    request = request.model_copy(update={"environments": [environment]})
    digest = hashlib.sha256(
        json.dumps(rows, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    ).hexdigest()
    claim = session.get(SourceClaimRow, "distribution-claim")
    claim.metadata_json = {
        **claim.metadata_json,
        "distribution_sha256": None,
        "joint_distribution_sha256": digest,
    }
    verified = verify_joint_environment_claims(
        session, request, matchup_subject_id=SUBJECT, now=NOW
    )
    assert verified[0]["joint_distribution_sha256"] == digest
    assert verified[0]["distribution_sha256"] is None


def test_tampered_empirical_joint_samples_are_rejected(session):
    request = setup_claim(session)
    rows = [
        {"p1": 10.0, "p2": 12.0, "p3": 18.0, "p4": 9.0},
        {"p1": 20.0, "p2": 15.0, "p3": 8.0, "p4": 14.0},
    ]
    environment = request.environments[0].model_copy(update={
        "player_outcomes": {},
        "joint_outcome_samples": rows,
    })
    request = request.model_copy(update={"environments": [environment]})
    digest = hashlib.sha256(
        json.dumps(rows, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    ).hexdigest()
    claim = session.get(SourceClaimRow, "distribution-claim")
    claim.metadata_json = {
        **claim.metadata_json,
        "distribution_sha256": None,
        "joint_distribution_sha256": digest,
    }
    changed = [dict(rows[0]), dict(rows[1])]
    changed[0]["p1"] = 999.0
    tampered = environment.model_copy(update={"joint_outcome_samples": changed})
    invalid = request.model_copy(update={"environments": [tampered]})
    with pytest.raises(PermissionError, match="joint player outcome samples"):
        verify_joint_environment_claims(
            session, invalid, matchup_subject_id=SUBJECT, now=NOW
        )
