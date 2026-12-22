from datetime import UTC, datetime

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.db.base import Base
from app.db.models import LeagueProfileRow
from app.db.repositories import get_league_profile
from app.services.sportsdataio_registry import ensure_sportsdataio_source


def test_league_profile_lookup_is_scoped_to_owner_provider_league_and_season():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    now = datetime(2026, 12, 22, tzinfo=UTC)
    with Session(engine) as session:
        session.add_all([
            LeagueProfileRow(
                owner_id="tenant-a", provider="yahoo", provider_user_id="y-a",
                provider_league_id="131831", provider_team_id="8", season=2026,
                configuration={"scoring_format": "ppr"}, configuration_hash="a" * 64,
                verification_state="partial", retrieved_at=now,
            ),
            LeagueProfileRow(
                owner_id="tenant-b", provider="yahoo", provider_user_id="y-b",
                provider_league_id="131831", provider_team_id="2", season=2026,
                configuration={"scoring_format": "standard"}, configuration_hash="b" * 64,
                verification_state="partial", retrieved_at=now,
            ),
        ])
        session.flush()

        a = get_league_profile(
            session, owner_id="tenant-a", provider="yahoo",
            provider_league_id="131831", season=2026,
        )
        b = get_league_profile(
            session, owner_id="tenant-b", provider="yahoo",
            provider_league_id="131831", season=2026,
        )
        other_season = get_league_profile(
            session, owner_id="tenant-a", provider="yahoo",
            provider_league_id="131831", season=2025,
        )
        assert a.provider_team_id == "8"
        assert b.provider_team_id == "2"
        assert a.configuration_hash != b.configuration_hash
        assert other_season is None
    engine.dispose()


def test_sportsdataio_registry_is_created_disabled_and_idempotent():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        source = ensure_sportsdataio_source(session)
        assert source.provider_key == "sportsdataio"
        assert source.enabled is False
        assert len(source.supported_categories) == 7
        session.flush()
        source.enabled = True  # Explicit operator action is preserved on re-check.
        session.flush()
        same = ensure_sportsdataio_source(session)
        assert same.id == source.id
        assert same.enabled is True
    engine.dispose()


def test_sportsdataio_registry_refuses_silent_authority_changes():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        source = ensure_sportsdataio_source(session)
        source.supported_categories = ["projection"]
        session.flush()
        with pytest.raises(ValueError, match="requires review"):
            ensure_sportsdataio_source(session)
    engine.dispose()
