from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.db.base import Base
from app.db.models import SourceClaimRow, SourceRegistryRow
from app.db.session import get_db_session
from app.main import app, settings


@pytest.fixture
def client(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'source-review.db'}")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        session.add(SourceRegistryRow(
            provider_key="approved-outlet",
            display_name="Approved Outlet",
            source_type="publisher",
            supported_categories=["injury"],
            enabled=True,
        ))
        session.commit()

    def override_session():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_db_session] = override_session
    monkeypatch.setattr(settings, "dna_operations_key", "test-operations-key")
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
    engine.dispose()


def claim_payload(**overrides):
    payload = {
        "category": "injury",
        "source_key": "approved-outlet",
        "publisher_name": "Approved Outlet",
        "publisher_url": "https://example.com/report/1",
        "author_name": "Reporter",
        "subject_type": "player",
        "subject_id": "nfl:player-1",
        "claim_type": "injury_status",
        "evidence_class": "projection",
        "claim_text": "Player is expected to be limited.",
        "published_at": "2026-12-28T12:00:00Z",
        "captured_at": "2026-12-28T12:00:00Z",
        "forecast_probability": 0.7,
        "metadata_json": {"reviewed": True},
    }
    payload.update(overrides)
    return payload


def test_source_claim_creation_requires_operator_authorization(client):
    response = client.post("/v1/operations/source-claims", json=claim_payload())
    assert response.status_code == 403


def test_operator_can_create_authorized_source_claim_and_resolve_outcome(client):
    headers = {"X-DNA-Operations-Key": "test-operations-key"}
    created = client.post(
        "/v1/operations/source-claims", json=claim_payload(), headers=headers
    )
    assert created.status_code == 200
    claim_id = created.json()["claim_id"]
    assert created.json()["status"] == "stored_immutable_operator_reviewed_claim"

    outcome = client.post(
        f"/v1/operations/source-claims/{claim_id}/outcomes",
        headers=headers,
        json={
            "actual_outcome": True,
            "target_at": "2026-12-29T12:00:00Z",
            "resolved_at": "2026-12-29T13:00:00Z",
            "outcome_definition_version": "injury-status-v1",
            "baseline_probability": 0.5,
        },
    )
    assert outcome.status_code == 200
    assert outcome.json()["status"] == "recorded_immutable_outcome"
    assert outcome.json()["horizon_bucket"] == "0-1d"

    disputed = client.post(
        f"/v1/operations/source-claims/{claim_id}/adjudications",
        headers=headers,
        json={
            "status": "disputed",
            "reviewer": "operator",
            "reason": "A second authoritative report conflicts with the initial resolution.",
            "recorded_at": "2026-12-29T14:00:00Z",
            "evidence_urls": ["https://example.com/correction"],
        },
    )
    assert disputed.status_code == 200
    assert disputed.json()["status"] == "disputed"

    scorecard = client.get(
        "/v1/operations/source-scorecards",
        headers=headers,
        params={
            "category": "injury",
            "horizon": "0-1d",
            "source_key": "approved-outlet",
        },
    )
    assert scorecard.status_code == 200
    assert scorecard.json()["status"] == "insufficient_sample"
    assert scorecard.json()["sample_size"] == 0
    assert scorecard.json()["excluded_disputed"] == 1


def test_source_claim_rejects_unapproved_category(client):
    response = client.post(
        "/v1/operations/source-claims",
        headers={"X-DNA-Operations-Key": "test-operations-key"},
        json=claim_payload(category="gambling"),
    )
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "category_not_approved"


def test_source_scorecard_requires_source_or_analyst_scope(client):
    response = client.get(
        "/v1/operations/source-scorecards",
        headers={"X-DNA-Operations-Key": "test-operations-key"},
        params={"category": "injury", "horizon": "0-1d"},
    )
    assert response.status_code == 422
