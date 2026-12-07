"""Encrypted, tenant-scoped storage for third-party OAuth credentials."""

from datetime import UTC, datetime
from typing import Any

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.models import OAuthTokenRow


class TokenVaultUnavailable(RuntimeError):
    """Raised when encryption is not safely configured or ciphertext cannot be opened."""


def _fernet() -> Fernet:
    key = get_settings().oauth_token_encryption_key
    if not key:
        raise TokenVaultUnavailable("OAuth token encryption is not configured")
    try:
        return Fernet(key.encode("ascii"))
    except (ValueError, UnicodeEncodeError) as exc:
        raise TokenVaultUnavailable("OAuth token encryption key is invalid") from exc


def _encrypt(value: str | None) -> str | None:
    if value is None:
        return None
    if not value:
        raise ValueError("OAuth token values must not be empty")
    return _fernet().encrypt(value.encode("utf-8")).decode("ascii")


def encrypt_oauth_secret(value: str) -> str:
    """Encrypt a short-lived OAuth secret using the configured token-vault key."""
    encrypted = _encrypt(value)
    if encrypted is None:
        raise ValueError("OAuth secret must not be empty")
    return encrypted


def decrypt_oauth_secret(value: str) -> str:
    """Decrypt a short-lived OAuth secret from the token vault."""
    decrypted = _decrypt(value)
    if decrypted is None:
        raise TokenVaultUnavailable("Stored OAuth secret is missing")
    return decrypted


def _decrypt(value: str | None) -> str | None:
    if value is None:
        return None
    try:
        return _fernet().decrypt(value.encode("ascii")).decode("utf-8")
    except (InvalidToken, UnicodeEncodeError, UnicodeDecodeError) as exc:
        raise TokenVaultUnavailable("Stored OAuth token cannot be decrypted") from exc


def store_oauth_tokens(
    session: Session,
    *,
    owner_id: str,
    provider: str,
    provider_user_id: str,
    access_token: str,
    refresh_token: str | None,
    token_type: str = "Bearer",
    scopes: list[str] | None = None,
    expires_at: datetime | None = None,
) -> OAuthTokenRow:
    """Encrypt credentials before storage and enforce tenant/provider identity uniqueness."""
    if not all((owner_id.strip(), provider.strip(), provider_user_id.strip(), access_token)):
        raise ValueError("OAuth owner, provider, provider user and access token are required")
    if expires_at is not None and (expires_at.tzinfo is None or expires_at.utcoffset() is None):
        raise ValueError("OAuth token expiry must be timezone-aware")
    normalized_provider = provider.strip().lower()
    row = session.scalar(
        select(OAuthTokenRow).where(
            OAuthTokenRow.owner_id == owner_id.strip(),
            OAuthTokenRow.provider == normalized_provider,
            OAuthTokenRow.provider_user_id == provider_user_id.strip(),
        )
    )
    values: dict[str, Any] = {
        "access_token_ciphertext": _encrypt(access_token),
        "refresh_token_ciphertext": _encrypt(refresh_token),
        "token_type": token_type.strip() or "Bearer",
        "scopes": sorted(set(scopes or [])),
        "expires_at": expires_at.astimezone(UTC) if expires_at else None,
    }
    if row is None:
        row = OAuthTokenRow(
            owner_id=owner_id.strip(),
            provider=normalized_provider,
            provider_user_id=provider_user_id.strip(),
            **values,
        )
        session.add(row)
    else:
        for key, value in values.items():
            setattr(row, key, value)
    session.flush()
    return row


def load_oauth_tokens(
    session: Session, *, owner_id: str, provider: str, provider_user_id: str
) -> dict[str, Any] | None:
    """Decrypt only the exact tenant/provider identity requested."""
    row = session.scalar(
        select(OAuthTokenRow).where(
            OAuthTokenRow.owner_id == owner_id.strip(),
            OAuthTokenRow.provider == provider.strip().lower(),
            OAuthTokenRow.provider_user_id == provider_user_id.strip(),
        )
    )
    if row is None:
        return None
    return {
        "access_token": _decrypt(row.access_token_ciphertext),
        "refresh_token": _decrypt(row.refresh_token_ciphertext),
        "token_type": row.token_type,
        "scopes": list(row.scopes),
        "expires_at": row.expires_at,
    }


def revoke_oauth_tokens(
    session: Session, *, owner_id: str, provider: str, provider_user_id: str
) -> bool:
    """Delete credentials only within the authenticated tenant's provider identity."""
    row = session.scalar(
        select(OAuthTokenRow).where(
            OAuthTokenRow.owner_id == owner_id.strip(),
            OAuthTokenRow.provider == provider.strip().lower(),
            OAuthTokenRow.provider_user_id == provider_user_id.strip(),
        )
    )
    if row is None:
        return False
    session.delete(row)
    session.flush()
    return True
