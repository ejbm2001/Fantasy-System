from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.db.base import Base
from app.db.models import OAuthStateRow
from app.services.oauth_state import (
    InvalidOAuthState,
    consume_oauth_state,
    create_oauth_state,
)


@pytest.fixture
def session():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        yield db
        db.rollback()
    engine.dispose()


def issue(session):
    now = datetime(2026, 12, 1, 12, tzinfo=UTC)
    raw = create_oauth_state(
        session,
        owner_id="dna-user-1",
        provider="Yahoo",
        redirect_uri="https://dna.example.com/oauth/yahoo/callback",
        now=now,
    )
    return raw, now


def test_state_is_random_and_only_digest_is_persisted(session):
    raw, _ = issue(session)
    row = session.scalar(select(OAuthStateRow))
    assert raw
    assert row is not None
    assert row.state_sha256 != raw
    assert len(row.state_sha256) == 64
    assert row.owner_id == "dna-user-1"
    assert row.provider == "yahoo"


def test_valid_state_is_consumed_exactly_once(session):
    raw, now = issue(session)
    row = consume_oauth_state(
        session,
        raw_state=raw,
        owner_id="dna-user-1",
        provider="yahoo",
        redirect_uri="https://dna.example.com/oauth/yahoo/callback",
        now=now + timedelta(minutes=1),
    )
    assert row.consumed_at.replace(tzinfo=UTC) == now + timedelta(minutes=1)
    with pytest.raises(InvalidOAuthState):
        consume_oauth_state(
            session,
            raw_state=raw,
            owner_id="dna-user-1",
            provider="yahoo",
            redirect_uri="https://dna.example.com/oauth/yahoo/callback",
            now=now + timedelta(minutes=2),
        )


@pytest.mark.parametrize(
    ("owner_id", "provider", "redirect_uri"),
    [
        ("attacker", "yahoo", "https://dna.example.com/oauth/yahoo/callback"),
        ("dna-user-1", "espn", "https://dna.example.com/oauth/yahoo/callback"),
        ("dna-user-1", "yahoo", "https://attacker.example/callback"),
    ],
)
def test_state_is_bound_to_owner_provider_and_exact_redirect(
    session, owner_id, provider, redirect_uri
):
    raw, now = issue(session)
    with pytest.raises(InvalidOAuthState):
        consume_oauth_state(
            session,
            raw_state=raw,
            owner_id=owner_id,
            provider=provider,
            redirect_uri=redirect_uri,
            now=now + timedelta(minutes=1),
        )
    # A mismatched attempt must not burn the legitimate user's state.
    row = consume_oauth_state(
        session,
        raw_state=raw,
        owner_id="dna-user-1",
        provider="yahoo",
        redirect_uri="https://dna.example.com/oauth/yahoo/callback",
        now=now + timedelta(minutes=2),
    )
    assert row.consumed_at is not None


def test_expired_state_is_rejected(session):
    raw, now = issue(session)
    with pytest.raises(InvalidOAuthState):
        consume_oauth_state(
            session,
            raw_state=raw,
            owner_id="dna-user-1",
            provider="yahoo",
            redirect_uri="https://dna.example.com/oauth/yahoo/callback",
            now=now + timedelta(minutes=6),
        )


def test_naive_timestamps_and_excessive_lifetimes_are_rejected(session):
    with pytest.raises(ValueError, match="timezone-aware"):
        create_oauth_state(
            session,
            owner_id="dna-user-1",
            provider="yahoo",
            redirect_uri="https://dna.example.com/callback",
            now=datetime(2026, 12, 1, 12),
        )
    with pytest.raises(ValueError, match="at most 10 minutes"):
        create_oauth_state(
            session,
            owner_id="dna-user-1",
            provider="yahoo",
            redirect_uri="https://dna.example.com/callback",
            lifetime=timedelta(minutes=11),
        )
