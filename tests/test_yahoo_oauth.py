from base64 import urlsafe_b64encode
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse

import httpx
import jwt
import pytest
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives.asymmetric import rsa
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.base import Base
from app.db.models import OAuthStateRow, OAuthTokenRow
from app.services import oauth_token_vault
from app.services.oauth_state import InvalidOAuthState
from app.services.oauth_token_vault import load_oauth_tokens, store_oauth_tokens
from app.services.yahoo_oauth import (
    YAHOO_ISSUER,
    YAHOO_JWKS_URI,
    YAHOO_TOKEN_ENDPOINT,
    YahooOAuthError,
    build_yahoo_authorization_url,
    complete_yahoo_oauth_callback,
    refresh_yahoo_access_token,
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


def authorization(session, settings):
    url = build_yahoo_authorization_url(
        session,
        owner_id="dna-user-1",
        settings=settings,
        now=NOW,
    )
    query = parse_qs(urlparse(url).query)
    return url, query


def signed_id_token(
    private_key, *, nonce, subject="yahoo-subject-123", audience="test-yahoo-client"
):
    return jwt.encode(
        {
            "iss": YAHOO_ISSUER,
            "aud": audience,
            "sub": subject,
            "nonce": nonce,
            "iat": int(NOW.timestamp()),
            "exp": int((NOW + timedelta(minutes=10)).timestamp()),
        },
        private_key,
        algorithm="RS256",
        headers={"kid": "test-key"},
    )


def jwks_factory(public_key):
    class FakeJWKClient:
        def __init__(self, uri, timeout=5):
            assert uri == YAHOO_JWKS_URI
            assert timeout == 5

        def get_signing_key_from_jwt(self, token):
            return SimpleNamespace(key=public_key)

    return FakeJWKClient


def test_authorization_url_uses_openid_pkce_and_hashed_state(session, settings):
    url, query = authorization(session, settings)
    row = session.scalar(select(OAuthStateRow))
    assert url.startswith("https://api.login.yahoo.com/oauth2/request_auth?")
    assert query["client_id"] == ["test-yahoo-client"]
    assert query["redirect_uri"] == [settings.yahoo_redirect_uri]
    assert query["response_type"] == ["code"]
    assert query["scope"] == ["openid fspt-r"]
    assert query["code_challenge_method"] == ["S256"]
    assert row is not None
    assert row.owner_id == "dna-user-1"
    assert row.nonce_sha256 == sha256(query["nonce"][0].encode()).hexdigest()
    assert row.state_sha256 != query["state"][0]
    assert row.code_verifier_ciphertext is not None
    verifier = oauth_token_vault.decrypt_oauth_secret(row.code_verifier_ciphertext)
    expected = urlsafe_b64encode(sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    assert query["code_challenge"] == [expected]
    assert "test-yahoo-secret" not in url


def test_callback_exchanges_code_validates_identity_and_encrypts_tokens(session, settings):
    _, query = authorization(session, settings)
    state = query["state"][0]
    nonce = query["nonce"][0]
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    id_token = signed_id_token(private_key, nonce=nonce)
    request_capture = {}

    def token_endpoint(request):
        request_capture["url"] = str(request.url)
        request_capture["auth"] = request.headers.get("Authorization")
        request_capture["body"] = parse_qs(request.content.decode())
        return httpx.Response(
            200,
            json={
                "access_token": "access-secret",
                "refresh_token": "refresh-secret",
                "token_type": "bearer",
                "expires_in": 3600,
                "id_token": id_token,
            },
        )

    verifier_row = session.scalar(select(OAuthStateRow))
    verifier = oauth_token_vault.decrypt_oauth_secret(verifier_row.code_verifier_ciphertext)
    user_id = complete_yahoo_oauth_callback(
        session,
        state=state,
        code="one-time-code",
        settings=settings,
        now=NOW,
        transport=httpx.MockTransport(token_endpoint),
        jwks_client_factory=jwks_factory(private_key.public_key()),
    )
    session.commit()

    assert user_id == "yahoo-subject-123"
    assert request_capture["url"] == YAHOO_TOKEN_ENDPOINT
    assert request_capture["auth"].startswith("Basic ")
    assert request_capture["body"]["grant_type"] == ["authorization_code"]
    assert request_capture["body"]["code"] == ["one-time-code"]
    assert request_capture["body"]["code_verifier"] == [verifier]
    assert request_capture["body"]["redirect_uri"] == [settings.yahoo_redirect_uri]
    tokens = load_oauth_tokens(
        session,
        owner_id="dna-user-1",
        provider="yahoo",
        provider_user_id=user_id,
    )
    assert tokens["access_token"] == "access-secret"
    assert tokens["refresh_token"] == "refresh-secret"
    assert tokens["scopes"] == ["fspt-r", "openid"]
    stored = session.scalar(select(OAuthStateRow))
    assert stored.consumed_at is not None
    token_row = session.scalar(select(OAuthTokenRow))
    assert token_row is not None
    assert "access-secret" not in token_row.access_token_ciphertext
    assert "refresh-secret" not in token_row.refresh_token_ciphertext


def test_callback_rejects_nonce_mismatch_and_consumes_state(session, settings):
    _, query = authorization(session, settings)
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    id_token = signed_id_token(private_key, nonce="attacker-nonce")

    def token_endpoint(request):
        return httpx.Response(
            200,
            json={
                "access_token": "access-secret",
                "refresh_token": "refresh-secret",
                "expires_in": 3600,
                "id_token": id_token,
            },
        )

    with pytest.raises(YahooOAuthError, match="nonce"):
        complete_yahoo_oauth_callback(
            session,
            state=query["state"][0],
            code="one-time-code",
            settings=settings,
            now=NOW,
            transport=httpx.MockTransport(token_endpoint),
            jwks_client_factory=jwks_factory(private_key.public_key()),
        )
    row = session.scalar(select(OAuthStateRow))
    assert row.consumed_at is not None
    assert (
        load_oauth_tokens(
            session,
            owner_id="dna-user-1",
            provider="yahoo",
            provider_user_id="yahoo-subject-123",
        )
        is None
    )


def test_callback_rejects_wrong_audience_and_state_replay(session, settings):
    _, query = authorization(session, settings)
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    id_token = signed_id_token(private_key, nonce=query["nonce"][0], audience="wrong-client")

    def token_endpoint(request):
        return httpx.Response(
            200,
            json={
                "access_token": "access-secret",
                "refresh_token": "refresh-secret",
                "expires_in": 3600,
                "id_token": id_token,
            },
        )

    with pytest.raises(YahooOAuthError, match="ID token"):
        complete_yahoo_oauth_callback(
            session,
            state=query["state"][0],
            code="one-time-code",
            settings=settings,
            now=NOW,
            transport=httpx.MockTransport(token_endpoint),
            jwks_client_factory=jwks_factory(private_key.public_key()),
        )
    with pytest.raises(InvalidOAuthState):
        complete_yahoo_oauth_callback(
            session,
            state=query["state"][0],
            code="another-code",
            settings=settings,
            now=NOW,
            transport=httpx.MockTransport(token_endpoint),
            jwks_client_factory=jwks_factory(private_key.public_key()),
        )


def test_authorization_requires_https_redirect_and_encryption_key(session):
    insecure = Settings(
        yahoo_client_id="client",
        yahoo_client_secret="secret",
        yahoo_redirect_uri="http://dna.example.com/callback",
        oauth_token_encryption_key=Fernet.generate_key().decode("ascii"),
    )
    with pytest.raises(YahooOAuthError, match="HTTPS"):
        build_yahoo_authorization_url(session, owner_id="dna-user-1", settings=insecure)


def test_refresh_rotates_refresh_token_and_persists_new_access_token(session, settings):
    store_oauth_tokens(
        session,
        owner_id="dna-user-1",
        provider="yahoo",
        provider_user_id="yahoo-subject-123",
        access_token="expired-access",
        refresh_token="old-refresh",
        scopes=["openid"],
        expires_at=NOW - timedelta(minutes=1),
    )
    captured = {}

    def token_endpoint(request):
        captured["body"] = parse_qs(request.content.decode())
        return httpx.Response(
            200,
            json={
                "access_token": "new-access",
                "refresh_token": "rotated-refresh",
                "token_type": "bearer",
                "expires_in": 3600,
            },
        )

    refreshed = refresh_yahoo_access_token(
        session,
        owner_id="dna-user-1",
        provider_user_id="yahoo-subject-123",
        settings=settings,
        now=NOW,
        transport=httpx.MockTransport(token_endpoint),
    )
    assert captured["body"]["grant_type"] == ["refresh_token"]
    assert captured["body"]["refresh_token"] == ["old-refresh"]
    assert refreshed["access_token"] == "new-access"
    assert refreshed["refresh_token"] == "rotated-refresh"
    assert refreshed["expires_at"].replace(tzinfo=UTC) == NOW + timedelta(hours=1)


def test_refresh_keeps_existing_refresh_token_when_provider_does_not_rotate(session, settings):
    store_oauth_tokens(
        session,
        owner_id="dna-user-1",
        provider="yahoo",
        provider_user_id="yahoo-subject-123",
        access_token="expired-access",
        refresh_token="stable-refresh",
        scopes=["openid"],
        expires_at=NOW - timedelta(minutes=1),
    )

    def token_endpoint(request):
        return httpx.Response(
            200,
            json={"access_token": "new-access", "expires_in": 1800},
        )

    refreshed = refresh_yahoo_access_token(
        session,
        owner_id="dna-user-1",
        provider_user_id="yahoo-subject-123",
        settings=settings,
        now=NOW,
        transport=httpx.MockTransport(token_endpoint),
    )
    assert refreshed["access_token"] == "new-access"
    assert refreshed["refresh_token"] == "stable-refresh"
    assert refreshed["expires_at"].replace(tzinfo=UTC) == NOW + timedelta(minutes=30)


def test_refresh_provider_outage_preserves_existing_credentials(session, settings):
    store_oauth_tokens(
        session,
        owner_id="dna-user-1",
        provider="yahoo",
        provider_user_id="yahoo-subject-123",
        access_token="expired-access",
        refresh_token="stable-refresh",
        scopes=["openid"],
        expires_at=NOW - timedelta(minutes=1),
    )

    def provider_outage(request):
        return httpx.Response(503, text="temporary provider outage")

    with pytest.raises(YahooOAuthError, match="refresh failed"):
        refresh_yahoo_access_token(
            session,
            owner_id="dna-user-1",
            provider_user_id="yahoo-subject-123",
            settings=settings,
            now=NOW,
            transport=httpx.MockTransport(provider_outage),
        )

    preserved = load_oauth_tokens(
        session,
        owner_id="dna-user-1",
        provider="yahoo",
        provider_user_id="yahoo-subject-123",
    )
    assert preserved["access_token"] == "expired-access"
    assert preserved["refresh_token"] == "stable-refresh"


def test_revoked_refresh_grant_preserves_credentials_for_explicit_reconnect(
    session, settings
):
    store_oauth_tokens(
        session,
        owner_id="dna-user-1",
        provider="yahoo",
        provider_user_id="yahoo-subject-123",
        access_token="expired-access",
        refresh_token="revoked-refresh",
        scopes=["openid"],
        expires_at=NOW - timedelta(minutes=1),
    )

    def revoked_grant(request):
        return httpx.Response(400, json={"error": "invalid_grant"})

    with pytest.raises(YahooOAuthError, match="refresh failed"):
        refresh_yahoo_access_token(
            session,
            owner_id="dna-user-1",
            provider_user_id="yahoo-subject-123",
            settings=settings,
            now=NOW,
            transport=httpx.MockTransport(revoked_grant),
        )

    preserved = load_oauth_tokens(
        session,
        owner_id="dna-user-1",
        provider="yahoo",
        provider_user_id="yahoo-subject-123",
    )
    assert preserved["access_token"] == "expired-access"
    assert preserved["refresh_token"] == "revoked-refresh"


def test_refresh_fails_closed_without_a_stored_refresh_token(session, settings):
    store_oauth_tokens(
        session,
        owner_id="dna-user-1",
        provider="yahoo",
        provider_user_id="yahoo-subject-123",
        access_token="expired-access",
        refresh_token=None,
    )
    with pytest.raises(YahooOAuthError, match="refresh token is not available"):
        refresh_yahoo_access_token(
            session,
            owner_id="dna-user-1",
            provider_user_id="yahoo-subject-123",
            settings=settings,
            now=NOW,
        )
