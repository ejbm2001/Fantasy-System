from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlparse

import jwt
import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app import main
from app.core.config import Settings
from app.db.base import Base
from app.db.models import OAuthStateRow
from app.db.session import get_db_session
from app.services import auth, oauth_token_vault
from app.services.oauth_state import consume_oauth_state_for_callback
from app.services.yahoo_oauth import build_yahoo_authorization_url

SECRET = "test-only-secret-that-is-at-least-32-characters-long"
CALLBACK = "https://dna.example.com/v1/oauth/yahoo/callback"


@pytest.fixture
def database_session():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        yield session
    engine.dispose()


@pytest.fixture
def client(database_session, monkeypatch):
    config = Settings(
        jwt_secret=SECRET,
        jwt_issuer="dna-auth",
        jwt_audience="dna-api",
        yahoo_client_id="test-yahoo-client",
        yahoo_client_secret="test-yahoo-secret",
        yahoo_redirect_uri=CALLBACK,
        oauth_token_encryption_key=Fernet.generate_key().decode("ascii"),
    )
    monkeypatch.setattr(auth, "get_settings", lambda: config)
    monkeypatch.setattr(oauth_token_vault, "get_settings", lambda: config)
    monkeypatch.setattr(main, "settings", config)

    def override_session():
        yield database_session

    app = main.app
    app.dependency_overrides[get_db_session] = override_session
    yield TestClient(app)
    app.dependency_overrides.clear()


def make_token(subject="alice"):
    now = datetime.now(UTC)
    return jwt.encode(
        {
            "sub": subject,
            "iss": "dna-auth",
            "aud": "dna-api",
            "iat": now,
            "exp": now + timedelta(minutes=5),
        },
        SECRET,
        algorithm="HS256",
    )


def test_authorize_route_requires_authentication(client):
    response = client.get("/v1/oauth/yahoo/authorize")
    assert response.status_code == 401


def test_authorize_route_redirects_to_yahoo_and_persists_tenant_state(client, database_session):
    response = client.get(
        "/v1/oauth/yahoo/authorize",
        headers={"Authorization": f"Bearer {make_token()}"},
        follow_redirects=False,
    )
    assert response.status_code == 302
    query = parse_qs(urlparse(response.headers["location"]).query)
    assert query["scope"] == ["openid fspt-r"]
    assert query["response_type"] == ["code"]
    row = database_session.scalar(select(OAuthStateRow))
    assert row is not None
    assert row.owner_id == "alice"
    assert row.provider == "yahoo"
    assert row.redirect_uri == CALLBACK
    assert row.nonce_sha256 is not None
    assert row.code_verifier_ciphertext is not None


def test_disconnect_route_revokes_only_the_authenticated_tenant_connection(
    client, database_session
):
    oauth_token_vault.store_oauth_tokens(
        database_session,
        owner_id="alice",
        provider="yahoo",
        provider_user_id="yahoo-subject-123",
        access_token="alice-access",
        refresh_token="alice-refresh",
    )
    oauth_token_vault.store_oauth_tokens(
        database_session,
        owner_id="bob",
        provider="yahoo",
        provider_user_id="yahoo-subject-123",
        access_token="bob-access",
        refresh_token="bob-refresh",
    )
    database_session.commit()

    response = client.post(
        "/v1/oauth/yahoo/disconnect",
        json={"provider_user_id": "yahoo-subject-123"},
        headers={"Authorization": f"Bearer {make_token('alice')}"},
    )

    assert response.status_code == 200
    assert response.json()["status"] == "disconnected"
    assert (
        oauth_token_vault.load_oauth_tokens(
            database_session,
            owner_id="alice",
            provider="yahoo",
            provider_user_id="yahoo-subject-123",
        )
        is None
    )
    bob_tokens = oauth_token_vault.load_oauth_tokens(
        database_session,
        owner_id="bob",
        provider="yahoo",
        provider_user_id="yahoo-subject-123",
    )
    assert bob_tokens["access_token"] == "bob-access"


def test_disconnect_route_requires_authentication(client):
    response = client.post(
        "/v1/oauth/yahoo/disconnect",
        json={"provider_user_id": "yahoo-subject-123"},
    )
    assert response.status_code == 401


def test_callback_consumes_state_without_requiring_a_bearer_token(
    client, database_session, monkeypatch
):
    from app import main as main_module

    state = build_yahoo_authorization_url(
        database_session,
        owner_id="alice",
        settings=main_module.settings,
    )
    raw_state = parse_qs(urlparse(state).query)["state"][0]
    called = {}

    def fake_complete(session, **kwargs):
        called.update(kwargs)
        consume_oauth_state_for_callback(
            session,
            raw_state=kwargs["state"],
            provider="yahoo",
            redirect_uri=CALLBACK,
        )
        session.commit()
        return "verified-yahoo-subject"

    monkeypatch.setattr(main_module, "complete_yahoo_oauth_callback", fake_complete)
    response = client.get(
        "/v1/oauth/yahoo/callback",
        params={"state": raw_state, "code": "one-time-code"},
    )
    assert response.status_code == 200
    assert response.json() == {"provider": "yahoo", "status": "connected"}
    assert called["code"] == "one-time-code"
    row = database_session.scalar(select(OAuthStateRow))
    assert row.consumed_at is not None


def test_denied_callback_consumes_state_and_returns_safe_error(client, database_session):
    response = client.get(
        "/v1/oauth/yahoo/authorize",
        headers={"Authorization": f"Bearer {make_token()}"},
        follow_redirects=False,
    )
    state = parse_qs(urlparse(response.headers["location"]).query)["state"][0]
    denied = client.get(
        "/v1/oauth/yahoo/callback",
        params={"state": state, "error": "access_denied"},
    )
    assert denied.status_code == 400
    assert denied.json()["detail"] == "Yahoo authorization was not granted"
    row = database_session.scalar(select(OAuthStateRow))
    assert row.consumed_at is not None
