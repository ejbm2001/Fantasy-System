"""Adversarial regression tests for Yahoo OpenID token validation."""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse

import httpx
import jwt
import pytest
from cryptography import x509
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import rsa
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.base import Base
from app.db.models import OAuthStateRow, OAuthTokenRow
from app.services import oauth_token_vault
from app.services.yahoo_oauth import (
    YAHOO_ISSUER,
    YAHOO_JWKS_URI,
    YahooOAuthError,
    build_yahoo_authorization_url,
    complete_yahoo_oauth_callback,
)

NOW = datetime.now(UTC)


@pytest.fixture
def session():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        yield db
        db.rollback()
    engine.dispose()


@pytest.fixture
def settings(monkeypatch):
    config = Settings(
        yahoo_client_id="test-yahoo-client",
        yahoo_client_secret="test-yahoo-secret",
        yahoo_redirect_uri="https://dna.example.com/v1/oauth/yahoo/callback",
        oauth_token_encryption_key=Fernet.generate_key().decode("ascii"),
    )
    monkeypatch.setattr(oauth_token_vault, "get_settings", lambda: config)
    return config


def fake_jwks(public_key):
    class FakeJWKClient:
        def __init__(self, uri, timeout=5):
            assert uri == YAHOO_JWKS_URI
            assert timeout == 5

        def get_signing_key_from_jwt(self, token):
            return SimpleNamespace(key=public_key)

    return FakeJWKClient


def run_callback(session, settings, *, claims, signing_key, verification_key=None):
    authorization_url = build_yahoo_authorization_url(
        session, owner_id="tenant-a", settings=settings, now=NOW
    )
    query = parse_qs(urlparse(authorization_url).query)
    state = query["state"][0]
    claims = {
        "iss": YAHOO_ISSUER,
        "aud": settings.yahoo_client_id,
        "sub": "yahoo-user-a",
        "nonce": query["nonce"][0],
        "iat": int(NOW.timestamp()),
        "exp": int((NOW + timedelta(minutes=5)).timestamp()),
        **claims,
    }
    id_token = jwt.encode(claims, signing_key, algorithm="RS256", headers={"kid": "test-key"})

    def token_endpoint(request):
        assert request.url.host == "api.login.yahoo.com"
        assert request.url.path.endswith("/oauth2/get_token")
        return httpx.Response(
            200,
            json={
                "access_token": "access-secret",
                "refresh_token": "refresh-secret",
                "expires_in": 3600,
                "id_token": id_token,
            },
        )

    try:
        return complete_yahoo_oauth_callback(
            session,
            state=state,
            code="single-use-code",
            settings=settings,
            now=NOW,
            transport=httpx.MockTransport(token_endpoint),
            jwks_client_factory=fake_jwks(verification_key or signing_key.public_key()),
        )
    except Exception:
        session.expire_all()
        raise


def test_callback_rejects_wrong_issuer_and_does_not_store_tokens(session, settings):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    with pytest.raises(YahooOAuthError, match="ID token"):
        run_callback(
            session,
            settings,
            claims={"iss": "https://attacker.example"},
            signing_key=key,
        )
    assert session.scalar(select(OAuthTokenRow)) is None


def test_callback_rejects_expired_id_token_and_does_not_store_tokens(session, settings):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    with pytest.raises(YahooOAuthError, match="ID token"):
        run_callback(
            session,
            settings,
            claims={"exp": int((NOW - timedelta(minutes=1)).timestamp())},
            signing_key=key,
        )
    assert session.scalar(select(OAuthTokenRow)) is None


def test_callback_rejects_signature_from_untrusted_key(session, settings):
    signing_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    attacker_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    with pytest.raises(YahooOAuthError, match="ID token"):
        run_callback(
            session,
            settings,
            claims={},
            signing_key=signing_key,
            verification_key=attacker_key.public_key(),
        )
    assert session.scalar(select(OAuthTokenRow)) is None


def test_callback_binds_saved_tokens_to_owner_from_one_time_state(session, settings):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    provider_user_id = run_callback(
        session,
        settings,
        claims={},
        signing_key=key,
    )
    token_row = session.scalar(select(OAuthTokenRow))
    state_row = session.scalar(select(OAuthStateRow))
    assert provider_user_id == "yahoo-user-a"
    assert token_row is not None
    assert token_row.owner_id == "tenant-a"
    assert token_row.provider == "yahoo"
    assert token_row.provider_user_id == provider_user_id
    assert state_row is not None
    assert state_row.consumed_at is not None
