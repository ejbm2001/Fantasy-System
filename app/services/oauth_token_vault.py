"""Tenant-isolated encryption-at-rest for OAuth credentials."""
from __future__ import annotations
from datetime import UTC, datetime
from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.core.config import get_settings, secret_value
from app.db.models import OAuthTokenRow

class TokenVaultUnavailable(RuntimeError):
    """OAuth encryption is not configured or ciphertext cannot be authenticated."""

def _fernet(settings) -> Fernet:
    key = secret_value(settings.oauth_encryption_key)
    if not key:
        raise TokenVaultUnavailable("OAuth encryption key is not configured")
    try:
        return Fernet(key.encode("ascii"))
    except (ValueError, UnicodeEncodeError) as exc:
        raise TokenVaultUnavailable("OAuth encryption key is invalid") from exc

def store_oauth_tokens(session: Session, *, owner_id: str, provider: str,
                       provider_user_id: str, tokens: dict, settings,
                       now: datetime | None = None) -> OAuthTokenRow:
    if not owner_id.strip() or not provider.strip() or not provider_user_id.strip():
        raise ValueError("tenant, provider, and provider user identity are required")
    if not isinstance(tokens, dict) or not isinstance(tokens.get("access_token"), str) or not tokens["access_token"]:
        raise ValueError("a non-empty access token is required")
    now = now or datetime.now(UTC)
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must be timezone-aware")
    expires_at = tokens.get("expires_at")
    if isinstance(expires_at, str):
        try:
            expires_at = datetime.fromisoformat(expires_at.replace("Z", "+00:00"))
        except ValueError as exc:
            raise ValueError("expires_at must be an ISO timestamp") from exc
    if expires_at is not None and (not isinstance(expires_at, datetime) or expires_at.tzinfo is None or expires_at.utcoffset() is None):
        raise ValueError("expires_at must be timezone-aware")
    cipher = _fernet(settings)
    row = session.scalar(select(OAuthTokenRow).where(
        OAuthTokenRow.owner_id == owner_id,
        OAuthTokenRow.provider == provider.lower(),
        OAuthTokenRow.provider_user_id == provider_user_id,
    ))
    access = cipher.encrypt(tokens["access_token"].encode("utf-8")).decode("ascii")
    refresh_value = tokens.get("refresh_token")
    refresh = cipher.encrypt(refresh_value.encode("utf-8")).decode("ascii") if isinstance(refresh_value, str) and refresh_value else None
    if row is None:
        row = OAuthTokenRow(owner_id=owner_id, provider=provider.lower(),
                            provider_user_id=provider_user_id,
                            access_token_ciphertext=access,
                            refresh_token_ciphertext=refresh)
        session.add(row)
    else:
        row.access_token_ciphertext = access
        row.refresh_token_ciphertext = refresh
        row.revoked_at = None
    row.token_type = str(tokens.get("token_type") or "Bearer")[:40]
    row.scopes = list(tokens.get("scopes") or [])
    row.expires_at = expires_at
    row.updated_at = now
    session.flush()
    return row

def load_oauth_tokens(session: Session, *, owner_id: str, provider: str,
                      provider_user_id: str, settings=None) -> dict | None:
    settings = settings or get_settings()
    row = session.scalar(select(OAuthTokenRow).where(
        OAuthTokenRow.owner_id == owner_id,
        OAuthTokenRow.provider == provider.lower(),
        OAuthTokenRow.provider_user_id == provider_user_id,
        OAuthTokenRow.revoked_at.is_(None),
    ))
    if row is None:
        return None
    cipher = _fernet(settings)
    try:
        access = cipher.decrypt(row.access_token_ciphertext.encode("ascii")).decode("utf-8")
        refresh = (cipher.decrypt(row.refresh_token_ciphertext.encode("ascii")).decode("utf-8")
                   if row.refresh_token_ciphertext else None)
    except (InvalidToken, UnicodeEncodeError, UnicodeDecodeError) as exc:
        raise TokenVaultUnavailable("Stored OAuth credentials failed authentication") from exc
    return {"access_token": access, "refresh_token": refresh,
            "token_type": row.token_type, "scopes": list(row.scopes or []),
            "expires_at": row.expires_at}

def revoke_oauth_tokens(session: Session, *, owner_id: str, provider: str,
                        provider_user_id: str, now: datetime | None = None) -> bool:
    now = now or datetime.now(UTC)
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must be timezone-aware")
    row = session.scalar(select(OAuthTokenRow).where(
        OAuthTokenRow.owner_id == owner_id,
        OAuthTokenRow.provider == provider.lower(),
        OAuthTokenRow.provider_user_id == provider_user_id,
        OAuthTokenRow.revoked_at.is_(None),
    ))
    if row is None:
        return False
    row.revoked_at = now
    row.updated_at = now
    session.flush()
    return True
