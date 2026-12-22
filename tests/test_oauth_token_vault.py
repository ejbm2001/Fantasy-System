from datetime import UTC, datetime, timedelta
from pydantic import SecretStr
import pytest
from cryptography.fernet import Fernet
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from types import SimpleNamespace
from app.db.base import Base
from app.db.models import OAuthTokenRow
from app.services.oauth_token_vault import (
    TokenVaultUnavailable, load_oauth_tokens, revoke_oauth_tokens, store_oauth_tokens,
)

def settings(key=None):
    return SimpleNamespace(oauth_encryption_key=SecretStr(key or Fernet.generate_key().decode("ascii")))

def test_token_vault_encrypts_and_isolates_tenants():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    cfg = settings()
    with Session(engine) as session:
        store_oauth_tokens(session, owner_id="tenant-a", provider="yahoo",
            provider_user_id="yahoo-1", tokens={"access_token":"secret-a","refresh_token":"refresh-a"},
            settings=cfg)
        row = session.query(OAuthTokenRow).one()
        assert "secret-a" not in row.access_token_ciphertext
        assert load_oauth_tokens(session, owner_id="tenant-a", provider="yahoo",
            provider_user_id="yahoo-1", settings=cfg)["access_token"] == "secret-a"
        assert load_oauth_tokens(session, owner_id="tenant-b", provider="yahoo",
            provider_user_id="yahoo-1", settings=cfg) is None
    engine.dispose()

def test_token_vault_refresh_and_revoke():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    cfg = settings()
    with Session(engine) as session:
        now = datetime(2026,12,22,12,tzinfo=UTC)
        store_oauth_tokens(session, owner_id="a", provider="yahoo", provider_user_id="u",
            tokens={"access_token":"old"}, settings=cfg, now=now)
        store_oauth_tokens(session, owner_id="a", provider="yahoo", provider_user_id="u",
            tokens={"access_token":"new","expires_at":now+timedelta(hours=1)}, settings=cfg, now=now)
        assert load_oauth_tokens(session, owner_id="a", provider="yahoo",
            provider_user_id="u", settings=cfg)["access_token"] == "new"
        assert revoke_oauth_tokens(session, owner_id="a", provider="yahoo",
            provider_user_id="u", now=now)
        assert load_oauth_tokens(session, owner_id="a", provider="yahoo",
            provider_user_id="u", settings=cfg) is None
    engine.dispose()

def test_token_vault_fails_closed_without_key_or_with_wrong_key():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        now = datetime(2026,12,22,12,tzinfo=UTC)
        cfg = settings()
        store_oauth_tokens(session, owner_id="a", provider="yahoo", provider_user_id="u",
            tokens={"access_token":"secret"}, settings=cfg, now=now)
        with pytest.raises(TokenVaultUnavailable):
            load_oauth_tokens(session, owner_id="a", provider="yahoo",
                provider_user_id="u", settings=settings())
        with pytest.raises(TokenVaultUnavailable):
            load_oauth_tokens(session, owner_id="a", provider="yahoo",
                provider_user_id="u", settings=SimpleNamespace(oauth_encryption_key=None))
    engine.dispose()
