from datetime import UTC, datetime, timedelta

import pytest
from cryptography.fernet import Fernet
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.base import Base
from app.db.models import OAuthTokenRow
from app.services.oauth_token_vault import (
    TokenVaultUnavailable,
    load_oauth_tokens,
    revoke_oauth_tokens,
    store_oauth_tokens,
)


@pytest.fixture
def session(monkeypatch):
    monkeypatch.setenv("OAUTH_TOKEN_ENCRYPTION_KEY", Fernet.generate_key().decode("ascii"))
    get_settings.cache_clear()
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        yield db
        db.rollback()
    engine.dispose()
    get_settings.cache_clear()


def test_tokens_are_encrypted_at_rest_and_round_trip(session):
    store_oauth_tokens(
        session,
        owner_id="dna-user-1",
        provider="Yahoo",
        provider_user_id="yahoo-user-9",
        access_token="secret-access",
        refresh_token="secret-refresh",
        scopes=["fspt-r", "profile"],
        expires_at=datetime.now(UTC) + timedelta(hours=1),
    )
    row = session.scalar(select(OAuthTokenRow))
    assert row is not None
    assert "secret-access" not in row.access_token_ciphertext
    assert "secret-refresh" not in row.refresh_token_ciphertext
    assert load_oauth_tokens(
        session, owner_id="dna-user-1", provider="yahoo", provider_user_id="yahoo-user-9"
    ) == {
        "access_token": "secret-access",
        "refresh_token": "secret-refresh",
        "token_type": "Bearer",
        "scopes": ["fspt-r", "profile"],
        "expires_at": row.expires_at,
    }


def test_token_lookup_is_tenant_scoped(session):
    store_oauth_tokens(
        session,
        owner_id="dna-user-1",
        provider="yahoo",
        provider_user_id="same-provider-user",
        access_token="tenant-one-token",
        refresh_token=None,
    )
    assert (
        load_oauth_tokens(
            session, owner_id="dna-user-2", provider="yahoo", provider_user_id="same-provider-user"
        )
        is None
    )


def test_token_upsert_and_tenant_scoped_revocation(session):
    store_oauth_tokens(
        session,
        owner_id="dna-user-1",
        provider="yahoo",
        provider_user_id="yahoo-user-9",
        access_token="old-token",
        refresh_token="old-refresh",
    )
    store_oauth_tokens(
        session,
        owner_id="dna-user-1",
        provider="yahoo",
        provider_user_id="yahoo-user-9",
        access_token="new-token",
        refresh_token=None,
    )
    loaded = load_oauth_tokens(
        session, owner_id="dna-user-1", provider="yahoo", provider_user_id="yahoo-user-9"
    )
    assert loaded["access_token"] == "new-token"
    assert loaded["refresh_token"] is None
    assert not revoke_oauth_tokens(
        session, owner_id="dna-user-2", provider="yahoo", provider_user_id="yahoo-user-9"
    )
    assert revoke_oauth_tokens(
        session, owner_id="dna-user-1", provider="yahoo", provider_user_id="yahoo-user-9"
    )
    assert (
        load_oauth_tokens(
            session, owner_id="dna-user-1", provider="yahoo", provider_user_id="yahoo-user-9"
        )
        is None
    )


def test_missing_or_invalid_encryption_key_fails_closed(session, monkeypatch):
    monkeypatch.setenv("OAUTH_TOKEN_ENCRYPTION_KEY", "not-a-fernet-key")
    get_settings.cache_clear()
    with pytest.raises(TokenVaultUnavailable, match="key is invalid"):
        store_oauth_tokens(
            session,
            owner_id="dna-user-1",
            provider="yahoo",
            provider_user_id="yahoo-user-9",
            access_token="secret",
            refresh_token=None,
        )
