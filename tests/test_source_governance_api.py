from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

import app.main as main_module
from app.core.config import Settings
from app.db.base import Base
from app.db.models import SourceGovernanceEventRow, SourceGovernanceRow, SourceRegistryRow
from app.db.session import get_db_session


@pytest.fixture
def database_session():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        session.add(SourceRegistryRow(
            provider_key="approved-test-feed", display_name="Test Feed",
            source_type="test", supported_categories=["projection", "injury"],
            authority_notes="Test-only source", enabled=True,
        ))
        session.commit()
        yield session
    engine.dispose()


@pytest.fixture
def client(database_session, monkeypatch):
    monkeypatch.setattr(main_module, "settings", Settings(dna_operations_key="ops-test"))
    def override_session():
        yield database_session
    main_module.app.dependency_overrides[get_db_session] = override_session
    yield TestClient(main_module.app)
    main_module.app.dependency_overrides.clear()


def payload(**overrides):
    values = {
        "trust_tier": "primary_authorized",
        "license_status": "confirmed",
        "timestamp_semantics": "source_observed_at",
        "supported_entity_types": ["player"],
        "freshness_seconds": {"projection": 3600},
        "policy_version": "test-policy-v1",
        "reviewed_by": "test-operator",
        "review_reference": "internal-review-2026-12-31",
        "reviewed_at": (datetime.now(UTC) - timedelta(minutes=1)).isoformat(),
        "active": True,
    }
    values.update(overrides)
    return values


def test_source_governance_requires_operations_authorization(client):
    response = client.put(
        "/v1/operations/sources/approved-test-feed/governance",
        json=payload(),
    )
    assert response.status_code == 403


def test_operator_can_register_and_revise_reviewed_source_policy(client, database_session):
    url = "/v1/operations/sources/approved-test-feed/governance"
    headers = {"X-DNA-Operations-Key": "ops-test"}
    created = client.put(url, headers=headers, json=payload())
    assert created.status_code == 200
    assert created.json()["active"] is True
    assert created.json()["policy_version"] == "test-policy-v1"
    row = database_session.get(SourceGovernanceRow, "approved-test-feed")
    assert row is not None
    assert row.license_status == "confirmed"

    revised = client.put(url, headers=headers, json=payload(
        policy_version="test-policy-v2",
        review_reference="internal-review-2027-01",
    ))
    assert revised.status_code == 200
    assert revised.json()["policy_version"] == "test-policy-v2"
    events = database_session.scalars(
        select(SourceGovernanceEventRow).where(
            SourceGovernanceEventRow.provider_key == "approved-test-feed"
        ).order_by(SourceGovernanceEventRow.policy_version)
    ).all()
    assert [event.action for event in events] == ["created", "revised"]
    assert [event.policy_version for event in events] == ["test-policy-v1", "test-policy-v2"]
    assert events[0].policy_snapshot["license_status"] == "confirmed"
    reused = client.put(url, headers=headers, json=payload(
        policy_version="test-policy-v1",
        review_reference="reused-old-review",
    ))
    assert reused.status_code == 409


def test_source_policy_cannot_claim_unregistered_coverage(client):
    response = client.put(
        "/v1/operations/sources/approved-test-feed/governance",
        headers={"X-DNA-Operations-Key": "ops-test"},
        json=payload(freshness_seconds={"projection": 3600, "waiver": 3600}),
    )
    assert response.status_code == 422


def test_active_policy_requires_confirmed_license_and_point_in_time_timestamp(client):
    response = client.put(
        "/v1/operations/sources/approved-test-feed/governance",
        headers={"X-DNA-Operations-Key": "ops-test"},
        json=payload(license_status="unknown"),
    )
    assert response.status_code == 422


def test_disabled_source_cannot_be_activated(client, database_session):
    source = database_session.scalar(
        select(SourceRegistryRow).where(SourceRegistryRow.provider_key == "approved-test-feed")
    )
    source.enabled = False
    database_session.commit()
    response = client.put(
        "/v1/operations/sources/approved-test-feed/governance",
        headers={"X-DNA-Operations-Key": "ops-test"},
        json=payload(),
    )
    assert response.status_code == 409


def test_policy_revision_must_change_policy_version(client):
    url = "/v1/operations/sources/approved-test-feed/governance"
    headers = {"X-DNA-Operations-Key": "ops-test"}
    assert client.put(url, headers=headers, json=payload()).status_code == 200
    assert client.put(url, headers=headers, json=payload()).status_code == 409
