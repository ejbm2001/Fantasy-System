from datetime import UTC, datetime

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.db.base import Base
from app.db.models import NFLPlayerRow, PlayerCrosswalkRow
from app.services.player_identity import (
    register_player_crosswalk,
    resolve_canonical_player_id,
)

NOW = datetime(2026, 12, 2, 12, tzinfo=UTC)


@pytest.fixture
def session():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add_all(
            [
                NFLPlayerRow(
                    canonical_player_id="nfl:player:1",
                    full_name="Example Receiver",
                    position="WR",
                    current_team="KC",
                    roster_status="active",
                    source_provider="official-roster",
                    source_record_id="roster-1",
                    retrieved_at=NOW,
                ),
                NFLPlayerRow(
                    canonical_player_id="nfl:player:2",
                    full_name="Example Running Back",
                    position="RB",
                    current_team="BUF",
                    roster_status="active",
                    source_provider="official-roster",
                    source_record_id="roster-2",
                    retrieved_at=NOW,
                ),
            ]
        )
        db.flush()
        yield db
    engine.dispose()


def test_register_and_resolve_exact_provider_id(session):
    mapping = register_player_crosswalk(
        session,
        provider=" Yahoo ",
        provider_player_id="  yahoo-123 ",
        canonical_player_id="nfl:player:1",
    )
    assert mapping.provider == "yahoo"
    assert resolve_canonical_player_id(
        session, provider="YAHOO", provider_player_id="yahoo-123"
    ) == "nfl:player:1"


def test_exact_retry_is_idempotent_and_does_not_duplicate(session):
    first = register_player_crosswalk(
        session,
        provider="yahoo",
        provider_player_id="yahoo-123",
        canonical_player_id="nfl:player:1",
    )
    retry = register_player_crosswalk(
        session,
        provider="yahoo",
        provider_player_id="yahoo-123",
        canonical_player_id="nfl:player:1",
    )
    assert retry.id == first.id
    assert session.query(PlayerCrosswalkRow).count() == 1


def test_provider_id_cannot_be_remapped(session):
    register_player_crosswalk(
        session,
        provider="yahoo",
        provider_player_id="yahoo-123",
        canonical_player_id="nfl:player:1",
    )
    with pytest.raises(ValueError, match="already mapped"):
        register_player_crosswalk(
            session,
            provider="yahoo",
            provider_player_id="yahoo-123",
            canonical_player_id="nfl:player:2",
        )


def test_unknown_provider_id_fails_closed_without_name_matching(session):
    with pytest.raises(LookupError, match="no canonical crosswalk"):
        resolve_canonical_player_id(
            session, provider="yahoo", provider_player_id="unknown-id"
        )


def test_crosswalk_requires_existing_canonical_player(session):
    with pytest.raises(LookupError, match="canonical player does not exist"):
        register_player_crosswalk(
            session,
            provider="yahoo",
            provider_player_id="yahoo-404",
            canonical_player_id="nfl:missing",
        )


def test_resolver_rejects_blank_identifiers(session):
    with pytest.raises(ValueError, match="required"):
        resolve_canonical_player_id(session, provider=" ", provider_player_id="123")
