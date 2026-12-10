"""Tenant-bound OAuth CSRF state lifecycle.

The raw state is returned once to the authorization URL builder; only its SHA-256
digest is persisted. Callback validation is atomic and single-use.
"""

import hashlib
import secrets
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.db.models import OAuthStateRow
from app.services.oauth_token_vault import encrypt_oauth_secret


class InvalidOAuthState(ValueError):
    """Raised for missing, expired, mismatched, or previously consumed state."""


def _utc_now(value: datetime | None = None) -> datetime:
    current = value or datetime.now(UTC)
    if current.tzinfo is None or current.utcoffset() is None:
        raise ValueError("OAuth state timestamps must be timezone-aware")
    return current.astimezone(UTC)


def _digest(raw_state: str) -> str:
    return hashlib.sha256(raw_state.encode("utf-8")).hexdigest()


def create_oauth_state(
    session: Session,
    *,
    owner_id: str,
    provider: str,
    redirect_uri: str,
    nonce: str | None = None,
    code_verifier: str | None = None,
    now: datetime | None = None,
    lifetime: timedelta = timedelta(minutes=5),
) -> str:
    """Create a cryptographically random state and persist only its digest."""
    issued_at = _utc_now(now)
    if not owner_id.strip() or not provider.strip() or not redirect_uri.strip():
        raise ValueError("OAuth owner, provider, and redirect URI are required")
    if lifetime <= timedelta(0) or lifetime > timedelta(minutes=10):
        raise ValueError("OAuth state lifetime must be greater than zero and at most 10 minutes")

    if (nonce is None) != (code_verifier is None):
        raise ValueError("OAuth nonce and PKCE verifier must be supplied together")
    if nonce is not None and (not nonce.strip() or not code_verifier or not code_verifier.strip()):
        raise ValueError("OAuth nonce and PKCE verifier must not be blank")

    raw_state = secrets.token_urlsafe(32)
    session.add(
        OAuthStateRow(
            state_sha256=_digest(raw_state),
            owner_id=owner_id,
            provider=provider.lower(),
            redirect_uri=redirect_uri,
            nonce_sha256=_digest(nonce) if nonce is not None else None,
            code_verifier_ciphertext=(
                encrypt_oauth_secret(code_verifier) if code_verifier is not None else None
            ),
            issued_at=issued_at,
            expires_at=issued_at + lifetime,
        )
    )
    session.flush()
    return raw_state


def consume_oauth_state(
    session: Session,
    *,
    raw_state: str,
    owner_id: str,
    provider: str,
    redirect_uri: str,
    now: datetime | None = None,
) -> OAuthStateRow:
    """Atomically consume valid state once, bound to the initiating tenant/context."""
    consumed_at = _utc_now(now)
    if not raw_state or not owner_id.strip() or not provider.strip() or not redirect_uri.strip():
        raise InvalidOAuthState("OAuth state is invalid or no longer usable")

    statement = (
        update(OAuthStateRow)
        .where(
            OAuthStateRow.state_sha256 == _digest(raw_state),
            OAuthStateRow.owner_id == owner_id,
            OAuthStateRow.provider == provider.lower(),
            OAuthStateRow.redirect_uri == redirect_uri,
            OAuthStateRow.consumed_at.is_(None),
            OAuthStateRow.expires_at > consumed_at,
        )
        .values(consumed_at=consumed_at)
        .execution_options(synchronize_session=False)
    )
    result = session.execute(statement)
    if result.rowcount != 1:
        raise InvalidOAuthState("OAuth state is invalid or no longer usable")

    row = session.query(OAuthStateRow).filter_by(state_sha256=_digest(raw_state)).one()
    return row


def consume_oauth_state_for_callback(
    session: Session,
    *,
    raw_state: str,
    provider: str,
    redirect_uri: str,
    now: datetime | None = None,
) -> OAuthStateRow:
    """Consume a one-time state capability and recover its authenticated owner binding."""
    if not raw_state or not provider.strip() or not redirect_uri.strip():
        raise InvalidOAuthState("OAuth state is invalid or no longer usable")
    row = session.scalar(
        select(OAuthStateRow).where(
            OAuthStateRow.state_sha256 == _digest(raw_state),
            OAuthStateRow.provider == provider.lower(),
            OAuthStateRow.redirect_uri == redirect_uri,
        )
    )
    if row is None:
        raise InvalidOAuthState("OAuth state is invalid or no longer usable")
    return consume_oauth_state(
        session,
        raw_state=raw_state,
        owner_id=row.owner_id,
        provider=provider,
        redirect_uri=redirect_uri,
        now=now,
    )
