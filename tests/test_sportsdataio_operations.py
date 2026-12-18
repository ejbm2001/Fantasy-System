from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.db.base import Base
from app.db.models import SourceRegistryRow
from app.db.session import get_db_session
from app.main import app
from app.schemas.identity import AuthenticatedUser
from app.services.auth import get_authenticated_user


@pytest.fixture
def session():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    with Session(engine, expire_on_commit=False) as db:
        yield db
        db.rollback()
    engine.dispose()


@pytest.fixture
def api_client(session):
    def override_user():
        return AuthenticatedUser(user_id="operations-test-user")

    def override_session():
        yield session

    app.dependency_overrides[get_authenticated_user] = override_user
    app.dependency_overrides[get_db_session] = override_session
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.clear()


def test_source_registration_requires_operations_credential(api_client, monkeypatch):
    monkeypatch.setattr("app.main.settings.dna_operations_key", "correct-secret")
    response = api_client.post("/v1/operations/sportsdataio/source/register")
    assert response.status_code == 403
    assert "correct-secret" not in response.text


def test_source_registration_is_disabled_by_default(api_client, session, monkeypatch):
    monkeypatch.setattr("app.main.settings.dna_operations_key", "correct-secret")
    response = api_client.post(
        "/v1/operations/sportsdataio/source/register",
        headers={"X-DNA-Operations-Key": "correct-secret"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["provider"] == "sportsdataio"
    assert body["enabled"] is False
    source = session.scalar(
        select(SourceRegistryRow).where(SourceRegistryRow.provider_key == "sportsdataio")
    )
    assert source is not None
    assert source.enabled is False
    assert len(body["supported_categories"]) == 7


def test_source_registration_does_not_disable_an_existing_enabled_source(
    api_client, session, monkeypatch
):
    from app.db.repositories import register_source

    register_source(
        session,
        provider_key="sportsdataio",
        display_name="SportsDataIO NFL",
        source_type="commercial_api",
        supported_categories=[
            "player_identity",
            "team_assignment",
            "injury",
            "game_status",
            "transaction",
            "depth_chart",
            "projection",
        ],
        enabled=True,
    )
    session.commit()
    monkeypatch.setattr("app.main.settings.dna_operations_key", "correct-secret")
    response = api_client.post(
        "/v1/operations/sportsdataio/source/register",
        headers={"X-DNA-Operations-Key": "correct-secret"},
    )
    assert response.status_code == 200
    assert response.json()["enabled"] is True


def test_source_enable_requires_operations_credential_and_api_key(
    api_client, monkeypatch
):
    monkeypatch.setattr("app.main.settings.dna_operations_key", "correct-secret")
    monkeypatch.setattr("app.main.settings.sportsdataio_api_key", "provider-key")
    unauthorized = api_client.post("/v1/operations/sportsdataio/source/enable")
    assert unauthorized.status_code == 403

    monkeypatch.setattr("app.main.settings.sportsdataio_api_key", None)
    unconfigured = api_client.post(
        "/v1/operations/sportsdataio/source/enable",
        headers={"X-DNA-Operations-Key": "correct-secret"},
    )
    assert unconfigured.status_code == 503


def test_source_enable_and_disable_are_explicit_operator_actions(
    api_client, session, monkeypatch
):
    monkeypatch.setattr("app.main.settings.dna_operations_key", "correct-secret")
    monkeypatch.setattr("app.main.settings.sportsdataio_api_key", "provider-key")
    headers = {"X-DNA-Operations-Key": "correct-secret"}

    enabled = api_client.post("/v1/operations/sportsdataio/source/enable", headers=headers)
    assert enabled.status_code == 200
    assert enabled.json()["enabled"] is True
    source = session.scalar(
        select(SourceRegistryRow).where(SourceRegistryRow.provider_key == "sportsdataio")
    )
    assert source.enabled is True

    disabled = api_client.post("/v1/operations/sportsdataio/source/disable", headers=headers)
    assert disabled.status_code == 200
    assert disabled.json()["enabled"] is False
    assert source.enabled is False


def test_nfl_sync_requires_operations_credential(api_client, monkeypatch):
    monkeypatch.setattr("app.main.settings.dna_operations_key", "correct-secret")
    response = api_client.post(
        "/v1/operations/sportsdataio/nfl/sync",
        params={
            "season": "2026REG",
            "week": 14,
            "transaction_date": "2026-12-07",
        },
    )
    assert response.status_code == 403


def test_nfl_sync_requires_configured_operations_key(api_client, monkeypatch):
    monkeypatch.setattr("app.main.settings.dna_operations_key", None)
    response = api_client.post(
        "/v1/operations/sportsdataio/nfl/sync",
        headers={"X-DNA-Operations-Key": "anything"},
        params={
            "season": "2026REG",
            "week": 14,
            "transaction_date": "2026-12-07",
        },
    )
    assert response.status_code == 503


def test_nfl_sync_validates_season_format(api_client, monkeypatch):
    monkeypatch.setattr("app.main.settings.dna_operations_key", "correct-secret")
    response = api_client.post(
        "/v1/operations/sportsdataio/nfl/sync",
        headers={"X-DNA-Operations-Key": "correct-secret"},
        params={
            "season": "bad-season",
            "week": 14,
            "transaction_date": "2026-12-07",
        },
    )
    assert response.status_code == 422


def test_nfl_sync_runs_one_batch_and_returns_ingestion_summary(api_client, monkeypatch):
    monkeypatch.setattr("app.main.settings.dna_operations_key", "correct-secret")
    calls = []

    def fake_sync(session, *, settings, season, week, transaction_date):
        calls.append((season, week, transaction_date))
        return {
            "provider": "sportsdataio",
            "status": "ingested",
            "unmapped_count": 0,
            "new_conflict_count": 0,
        }

    monkeypatch.setattr("app.main.sync_sportsdataio_nfl", fake_sync)
    response = api_client.post(
        "/v1/operations/sportsdataio/nfl/sync",
        headers={"X-DNA-Operations-Key": "correct-secret"},
        params={
            "season": "2026REG",
            "week": 14,
            "transaction_date": "2026-12-07",
        },
    )
    assert response.status_code == 200
    assert response.json()["status"] == "ingested"
    assert calls == [("2026REG", 14, date(2026, 12, 7))]


def test_nfl_sync_blocks_disabled_source_without_exposing_details(api_client, monkeypatch):
    monkeypatch.setattr("app.main.settings.dna_operations_key", "correct-secret")

    def disabled_source(*args, **kwargs):
        raise PermissionError("private registry detail")

    monkeypatch.setattr("app.main.sync_sportsdataio_nfl", disabled_source)
    response = api_client.post(
        "/v1/operations/sportsdataio/nfl/sync",
        headers={"X-DNA-Operations-Key": "correct-secret"},
        params={
            "season": "2026REG",
            "week": 14,
            "transaction_date": "2026-12-07",
        },
    )
    assert response.status_code == 409
    assert "private registry detail" not in response.text


def test_nfl_sync_hides_provider_errors_and_reports_no_partial_commit(api_client, monkeypatch):
    monkeypatch.setattr("app.main.settings.dna_operations_key", "correct-secret")

    def provider_failure(*args, **kwargs):
        raise RuntimeError("private API key diagnostic")

    monkeypatch.setattr("app.main.sync_sportsdataio_nfl", provider_failure)
    response = api_client.post(
        "/v1/operations/sportsdataio/nfl/sync",
        headers={"X-DNA-Operations-Key": "correct-secret"},
        params={
            "season": "2026REG",
            "week": 14,
            "transaction_date": "2026-12-07",
        },
    )
    assert response.status_code == 502
    assert "private API key diagnostic" not in response.text
    assert "no partial batch was committed" in response.text



def test_feed_allowlist_management_requires_operator_key(api_client, session, monkeypatch):
    monkeypatch.setattr("app.main.settings.dna_operations_key", "correct-secret")
    from app.db.repositories import register_source
    register_source(session, provider_key="news-outlet", display_name="News Outlet",
        source_type="publisher", supported_categories=["roster"], enabled=False)
    session.commit()
    denied = api_client.put("/v1/operations/sources/news-outlet/feeds",
        json={"feed_urls": ["https://example.com/rss.xml"]})
    assert denied.status_code == 403
    accepted = api_client.put("/v1/operations/sources/news-outlet/feeds",
        headers={"X-DNA-Operations-Key": "correct-secret"},
        json={"feed_urls": ["https://example.com/rss.xml"]})
    assert accepted.status_code == 200
    assert accepted.json()["enabled"] is False
    assert accepted.json()["feed_urls"] == ["https://example.com/rss.xml"]


def test_feed_allowlist_rejects_unsafe_urls_and_keeps_source_disabled(api_client, session, monkeypatch):
    monkeypatch.setattr("app.main.settings.dna_operations_key", "correct-secret")
    from app.db.repositories import register_source
    register_source(session, provider_key="news-outlet", display_name="News Outlet",
        source_type="publisher", supported_categories=["roster"], enabled=False)
    session.commit()
    response = api_client.put("/v1/operations/sources/news-outlet/feeds",
        headers={"X-DNA-Operations-Key": "correct-secret"},
        json={"feed_urls": ["http://127.0.0.1/private"]})
    assert response.status_code == 422
    assert session.scalar(select(SourceRegistryRow).where(
        SourceRegistryRow.provider_key == "news-outlet"
    )).feed_urls == []


def test_feed_poll_endpoint_returns_candidates_for_review_not_claims(api_client, session, monkeypatch):
    monkeypatch.setattr("app.main.settings.dna_operations_key", "correct-secret")
    from app.db.repositories import register_source
    register_source(session, provider_key="news-outlet", display_name="News Outlet",
        source_type="publisher", supported_categories=["roster"], enabled=True)
    source = session.scalar(select(SourceRegistryRow).where(
        SourceRegistryRow.provider_key == "news-outlet"
    ))
    source.feed_urls = ["https://example.com/rss.xml"]
    session.commit()
    monkeypatch.setattr("app.main.poll_registered_source_feeds", lambda *a, **k: {
        "source_key": "news-outlet", "status": "completed", "feeds_checked": 1,
        "feeds_succeeded": 1, "feeds_failed": 0, "duplicate_items_removed": 0,
        "review_candidates": [{"title": "Depth chart update", "review_required": True}],
        "feeds": [], "claim_persistence": "not_performed_requires_human_classification",
    })
    response = api_client.post("/v1/operations/sources/news-outlet/poll",
        headers={"X-DNA-Operations-Key": "correct-secret"})
    assert response.status_code == 200
    assert response.json()["review_candidates"][0]["review_required"] is True
    assert response.json()["claim_persistence"] == "not_performed_requires_human_classification"
