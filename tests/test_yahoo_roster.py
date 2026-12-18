from datetime import UTC, datetime

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.db.base import Base
from app.db.models import NFLPlayerRow
from app.services.player_identity import register_player_crosswalk
from app.services.yahoo_roster import parse_yahoo_roster_players

NOW = datetime(2026, 12, 1, 12, tzinfo=UTC)


@pytest.fixture
def session():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add(
            NFLPlayerRow(
                canonical_player_id="nfl:player:1",
                full_name="Canonical Receiver",
                position="WR",
                current_team="KC",
                roster_status="active",
                source_provider="nflverse",
                source_record_id="nflverse:player:1",
                retrieved_at=NOW,
            )
        )
        db.flush()
        register_player_crosswalk(
            db,
            provider="yahoo",
            provider_player_id="yahoo-123",
            canonical_player_id="nfl:player:1",
        )
        yield db
    engine.dispose()


def test_yahoo_roster_uses_exact_crosswalk_and_preserves_unverified_eligibility(session):
    payload = {
        "fantasy_content": {
            "team": [
                {
                    "roster": {
                        "players": {
                            "player": [
                                {
                                    "player_id": "yahoo-123",
                                    "name": {"full": "Different Provider Display Name"},
                                    "display_position": "WR",
                                    "eligible_positions": [
                                        {"position": "WR"},
                                        {"position": "W/R/T"},
                                    ],
                                }
                            ]
                        }
                    }
                }
            ]
        }
    }

    result = parse_yahoo_roster_players(session, payload)

    assert len(result) == 1
    assert result[0].provider_player_id == "yahoo-123"
    assert result[0].canonical_player_id == "nfl:player:1"
    assert result[0].full_name == "Canonical Receiver"
    assert result[0].eligible_positions == ("WR", "W/R/T")
    assert result[0].eligibility_state == "provider_observed_unverified"


def test_unknown_yahoo_player_id_fails_closed_without_name_matching(session):
    payload = {
        "players": {
            "player": [
                {
                    "player_id": "unknown-yahoo-id",
                    "name": {"full": "Canonical Receiver"},
                    "display_position": "WR",
                }
            ]
        }
    }
    with pytest.raises(LookupError, match="no canonical crosswalk"):
        parse_yahoo_roster_players(session, payload)


def test_yahoo_position_conflict_fails_closed(session):
    payload = {
        "players": {
            "player": [
                {
                    "player_id": "yahoo-123",
                    "name": {"full": "Canonical Receiver"},
                    "display_position": "RB",
                }
            ]
        }
    }
    with pytest.raises(ValueError, match="position conflicts"):
        parse_yahoo_roster_players(session, payload)


def test_yahoo_roster_requires_recognizable_player_records(session):
    with pytest.raises(ValueError, match="no recognizable"):
        parse_yahoo_roster_players(session, {"players": []})


def test_duplicate_yahoo_player_id_fails_closed(session):
    payload = {
        "players": {
            "player": [
                {
                    "player_id": "yahoo-123",
                    "name": {"full": "Canonical Receiver"},
                    "display_position": "WR",
                },
                {
                    "player_id": "yahoo-123",
                    "name": {"full": "Canonical Receiver"},
                    "display_position": "WR",
                },
            ]
        }
    }
    with pytest.raises(ValueError, match="duplicate provider player identities"):
        parse_yahoo_roster_players(session, payload)


def test_distinct_yahoo_ids_cannot_duplicate_one_canonical_player(session):
    register_player_crosswalk(
        session,
        provider="yahoo",
        provider_player_id="yahoo-456",
        canonical_player_id="nfl:player:1",
    )
    payload = {
        "players": {
            "player": [
                {
                    "player_id": "yahoo-123",
                    "name": {"full": "Canonical Receiver"},
                    "display_position": "WR",
                },
                {
                    "player_id": "yahoo-456",
                    "name": {"full": "Canonical Receiver"},
                    "display_position": "WR",
                },
            ]
        }
    }
    with pytest.raises(ValueError, match="duplicate canonical player identities"):
        parse_yahoo_roster_players(session, payload)


def test_yahoo_roster_preserves_selected_slot_and_does_not_infer_lock_state(session):
    payload = {
        "players": {
            "player": [
                {
                    "player_id": "yahoo-123",
                    "name": {"full": "Canonical Receiver"},
                    "display_position": "WR",
                    "eligible_positions": [{"position": "WR"}],
                    "selected_position": [{"position": "W/R/T"}],
                },
                {
                    "player_id": "yahoo-456",
                    "name": {"full": "Bench Receiver"},
                    "display_position": "WR",
                    "eligible_positions": [{"position": "WR"}],
                    "selected_position": {"position": "BN"},
                },
            ]
        }
    }
    register_player_crosswalk(
        session,
        provider="yahoo",
        provider_player_id="yahoo-456",
        canonical_player_id="nfl:player:1",
    )
    # The same canonical identity cannot appear twice in one roster; test each slot
    # independently so this fixture continues to enforce duplicate-identity safety.
    payload["players"]["player"].pop()
    starter = parse_yahoo_roster_players(session, payload)[0]
    assert starter.selected_position == "W/R/T"
    assert starter.lineup_slot_state == "assigned_non_bench_slot"
    assert starter.lock_state == "unknown"

    bench_payload = {
        "players": {
            "player": [
                {
                    "player_id": "yahoo-456",
                    "name": {"full": "Bench Receiver"},
                    "display_position": "WR",
                    "eligible_positions": [{"position": "WR"}],
                    "selected_position": {"position": "BN"},
                }
            ]
        }
    }
    bench = parse_yahoo_roster_players(session, bench_payload)[0]
    assert bench.selected_position == "BN"
    assert bench.lineup_slot_state == "bench"
    assert bench.lock_state == "unknown"
