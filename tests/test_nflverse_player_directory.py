from datetime import UTC, datetime

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.db.base import Base
from app.db.models import NFLPlayerRow, PlayerCrosswalkRow
from app.integrations.nflverse_player_directory import (
    PlayerDirectoryError,
    import_nflverse_player_directory,
    parse_nflverse_player_directory,
)
from app.services.player_identity import resolve_canonical_player_id

NOW = datetime(2026, 12, 18, 12, tzinfo=UTC)


@pytest.fixture
def session():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        yield db
    engine.dispose()


def test_directory_parser_uses_gsis_and_preserves_exact_provider_ids():
    rows = parse_nflverse_player_directory(
        "gsis_id,display_name,position,team,status,yahoo_id,espn_id,sleeper_id\n"
        "00-0039999,Test Receiver,WR,BUF,Active,12345,67890,abcde\n",
        retrieved_at=NOW,
    )
    assert rows == [{
        "gsis_id": "00-0039999",
        "full_name": "Test Receiver",
        "position": "WR",
        "team": "BUF",
        "status": "active",
        "yahoo_id": "12345",
        "espn_id": "67890",
        "sleeper_id": "abcde",
    }]


def test_directory_parser_rejects_missing_columns_and_duplicate_gsis_ids():
    with pytest.raises(PlayerDirectoryError, match="missing required columns"):
        parse_nflverse_player_directory("display_name,position\nPlayer,WR\n")
    duplicate = (
        "gsis_id,display_name,position\n"
        "gsis-1,Player One,WR\n"
        "gsis-1,Player Two,RB\n"
    )
    with pytest.raises(PlayerDirectoryError, match="duplicate GSIS"):
        parse_nflverse_player_directory(duplicate)


def test_import_creates_canonical_players_and_exact_provider_crosswalks(session):
    rows = [{
        "gsis_id": "gsis-1",
        "full_name": "Test Receiver",
        "position": "WR",
        "team": "BUF",
        "status": "active",
        "yahoo_id": "yahoo-1",
        "espn_id": "espn-1",
        "sleeper_id": "sleeper-1",
    }]
    counts = import_nflverse_player_directory(session, rows, retrieved_at=NOW)
    assert counts == {
        "players_created": 1,
        "players_updated": 0,
        "crosswalks_created": 4,
    }
    assert resolve_canonical_player_id(
        session, provider="nflverse", provider_player_id="gsis-1"
    ) == "gsis:gsis-1"
    assert resolve_canonical_player_id(
        session, provider="yahoo", provider_player_id="yahoo-1"
    ) == "gsis:gsis-1"
    assert resolve_canonical_player_id(
        session, provider="espn", provider_player_id="espn-1"
    ) == "gsis:gsis-1"
    assert resolve_canonical_player_id(
        session, provider="sleeper", provider_player_id="sleeper-1"
    ) == "gsis:gsis-1"


def test_import_is_idempotent_and_refreshes_directory_metadata(session):
    initial = {
        "gsis_id": "gsis-1",
        "full_name": "Test Receiver",
        "position": "WR",
        "team": "BUF",
        "status": "active",
        "yahoo_id": "yahoo-1",
    }
    import_nflverse_player_directory(session, [initial], retrieved_at=NOW)
    updated = {**initial, "team": "PIT", "status": "practice squad"}
    counts = import_nflverse_player_directory(
        session, [updated], retrieved_at=datetime(2026, 12, 19, tzinfo=UTC)
    )
    player = session.get(NFLPlayerRow, "gsis:gsis-1")
    assert counts == {
        "players_created": 0,
        "players_updated": 1,
        "crosswalks_created": 0,
    }
    assert player.current_team == "PIT"
    assert player.roster_status == "practice squad"
    assert session.query(PlayerCrosswalkRow).count() == 2


def test_import_rejects_conflicting_identity_and_rolls_back_batch(session):
    original = {
        "gsis_id": "gsis-1",
        "full_name": "Test Receiver",
        "position": "WR",
        "team": "BUF",
    }
    import_nflverse_player_directory(session, [original], retrieved_at=NOW)
    conflicting = {**original, "full_name": "Different Person"}
    new_player = {
        "gsis_id": "gsis-2",
        "full_name": "New Player",
        "position": "RB",
        "team": "NYJ",
    }
    with pytest.raises(ValueError, match="conflicts with existing canonical name"):
        import_nflverse_player_directory(
            session, [new_player, conflicting], retrieved_at=NOW
        )
    assert session.get(NFLPlayerRow, "gsis:gsis-2") is None


def test_import_never_uses_name_to_resolve_an_unprovided_provider_id(session):
    row = {
        "gsis_id": "gsis-1",
        "full_name": "Same Name",
        "position": "WR",
        "team": "BUF",
    }
    import_nflverse_player_directory(session, [row], retrieved_at=NOW)
    with pytest.raises(LookupError, match="no canonical crosswalk"):
        resolve_canonical_player_id(
            session, provider="sportsdataio", provider_player_id="sdi-unknown"
        )


def test_import_rejects_crosswalk_remapping(session):
    first = {
        "gsis_id": "gsis-1",
        "full_name": "Player One",
        "position": "WR",
        "team": "BUF",
        "yahoo_id": "shared-yahoo-id",
    }
    second = {
        "gsis_id": "gsis-2",
        "full_name": "Player Two",
        "position": "RB",
        "team": "NYJ",
        "yahoo_id": "shared-yahoo-id",
    }
    import_nflverse_player_directory(session, [first], retrieved_at=NOW)
    with pytest.raises(ValueError, match="already mapped"):
        import_nflverse_player_directory(session, [second], retrieved_at=NOW)
    assert session.get(NFLPlayerRow, "gsis:gsis-2") is None
