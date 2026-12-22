"""Replay-resistant, tenant-bound OAuth state capabilities."""
from __future__ import annotations
import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from sqlalchemy import select, update
from sqlalchemy.orm import Session
from app.db.models import OAuthStateRow

class InvalidOAuthState(ValueError):
    """OAuth state is absent, expired, consumed, or bound to another provider."""

def _aware(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        return value.replace(tzinfo=UTC)
    return value

def issue_oauth_state(session: Session, *, owner_id: str, provider: str,
                      now: datetime | None = None, ttl_seconds: int = 600) -> str:
    now = now or datetime.now(UTC)
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must be timezone-aware")
    if not owner_id.strip() or not provider.strip():
        raise ValueError("owner and provider are required")
    if not 60 <= ttl_seconds <= 1800:
        raise ValueError("OAuth state lifetime must be between 60 and 1800 seconds")
    raw_state = secrets.token_urlsafe(32)
    row = OAuthStateRow(
        state_hash=hashlib.sha256(raw_state.encode("utf-8")).hexdigest(),
        owner_id=owner_id, provider=provider.lower(),
        expires_at=now + timedelta(seconds=ttl_seconds),
    )
    session.add(row)
    session.flush()
    return raw_state

def consume_oauth_state(session: Session, *, state: str, provider: str,
                        now: datetime | None = None) -> str:
    now = now or datetime.now(UTC)
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must be timezone-aware")
    if not isinstance(state, str) or len(state) < 20 or not provider.strip():
        raise InvalidOAuthState("OAuth state is invalid")
    digest = hashlib.sha256(state.encode("utf-8")).hexdigest()
    result = session.execute(
        update(OAuthStateRow)
        .where(
            OAuthStateRow.state_hash == digest,
            OAuthStateRow.provider == provider.lower(),
            OAuthStateRow.consumed_at.is_(None),
            OAuthStateRow.expires_at > now,
        )
        .values(consumed_at=now)
        .execution_options(synchronize_session=False)
    )
    if result.rowcount != 1:
        raise InvalidOAuthState("OAuth state is invalid, expired, or already consumed")
    row = session.scalar(select(OAuthStateRow).where(OAuthStateRow.state_hash == digest))
    if row is None:
        raise InvalidOAuthState("OAuth state is invalid")
    return row.owner_id
