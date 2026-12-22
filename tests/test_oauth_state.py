from datetime import UTC, datetime, timedelta
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from app.db.base import Base
from app.db.models import OAuthStateRow
from app.services.oauth_state import InvalidOAuthState, issue_oauth_state, consume_oauth_state

def test_oauth_state_is_one_time_and_tenant_bound():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    now = datetime(2026, 12, 22, 12, tzinfo=UTC)
    with Session(engine) as session:
        state = issue_oauth_state(session, owner_id="tenant-a", provider="yahoo", now=now)
        row = session.query(OAuthStateRow).one()
        assert row.state_hash != state
        assert len(row.state_hash) == 64
        assert consume_oauth_state(session, state=state, provider="yahoo", now=now) == "tenant-a"
        with pytest.raises(InvalidOAuthState):
            consume_oauth_state(session, state=state, provider="yahoo", now=now)
    engine.dispose()

def test_oauth_state_rejects_wrong_provider_and_expiry():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    now = datetime(2026, 12, 22, 12, tzinfo=UTC)
    with Session(engine) as session:
        wrong_provider = issue_oauth_state(session, owner_id="tenant-a", provider="yahoo", now=now)
        with pytest.raises(InvalidOAuthState):
            consume_oauth_state(session, state=wrong_provider, provider="other", now=now)
        expired = issue_oauth_state(session, owner_id="tenant-a", provider="yahoo", now=now)
        with pytest.raises(InvalidOAuthState):
            consume_oauth_state(session, state=expired, provider="yahoo", now=now+timedelta(minutes=11))
    engine.dispose()

def test_oauth_state_lifetime_and_clock_validation():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        with pytest.raises(ValueError, match="lifetime"):
            issue_oauth_state(session, owner_id="tenant-a", provider="yahoo", ttl_seconds=10)
        with pytest.raises(ValueError, match="timezone-aware"):
            issue_oauth_state(session, owner_id="tenant-a", provider="yahoo",
                              now=datetime(2026, 12, 22))
    engine.dispose()
