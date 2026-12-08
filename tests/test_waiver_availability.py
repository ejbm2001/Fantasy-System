from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.db.base import Base
from app.db.models import LeagueProfileRow, LeagueRosterPlayerRow
from app.services.waiver_availability import (
    WaiverPoolSnapshot,
    evaluate_waiver_move_eligibility,
)


@pytest.fixture
def session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        now = datetime(2026, 12, 7, 12, tzinfo=UTC)
        db.add(
            LeagueProfileRow(
                owner_id="tenant-a",
                provider="yahoo",
                provider_user_id="yahoo-user-1",
                provider_league_id="league-a",
                provider_team_id="team-1",
                season=2026,
                configuration={"roster": {"RB": 2}},
                configuration_hash="a" * 64,
                verification_state="verified",
                retrieved_at=now,
            )
        )
        db.add(
            LeagueRosterPlayerRow(
                owner_id="tenant-a",
                provider="yahoo",
                provider_user_id="yahoo-user-1",
                provider_league_id="league-a",
                season=2026,
                canonical_player_id="player-drop",
                position="RB",
                eligible_positions=["RB"],
                verification_state="verified",
                source_provider="yahoo",
                source_record_id="yahoo-player-drop",
                retrieved_at=now,
            )
        )
        db.flush()
        yield db
    engine.dispose()


def make_pool(**overrides):
    values = {
        "owner_id": "tenant-a",
        "provider": "yahoo",
        "provider_user_id": "yahoo-user-1",
        "provider_league_id": "league-a",
        "season": 2026,
        "source_provider": "yahoo",
        "source_record_id": "yahoo-league-available-players-1",
        "verification_state": "verified",
        "complete": True,
        "retrieved_at": datetime(2026, 12, 7, 12, tzinfo=UTC),
        "available_player_ids": ("player-add", "player-other"),
    }
    values.update(overrides)
    return WaiverPoolSnapshot(**values)


def evaluate(session, pool=None, **overrides):
    values = {
        "owner_id": "tenant-a",
        "provider": "yahoo",
        "league_id": "league-a",
        "season": 2026,
        "add_player_id": "player-add",
        "drop_player_id": "player-drop",
        "pool": pool or make_pool(),
        "now": datetime(2026, 12, 7, 12, 5, tzinfo=UTC),
    }
    values.update(overrides)
    return evaluate_waiver_move_eligibility(session, **values)


def test_verified_pool_and_roster_allow_exact_scoped_move(session):
    result = evaluate(session)
    assert result.status == "allow"
    assert result.reasons == ()
    assert result.add_player_id == "player-add"
    assert result.drop_player_id == "player-drop"


@pytest.mark.parametrize(
    ("pool", "reason"),
    [
        (None, "unavailable"),
        (make_pool(complete=False), "incomplete"),
        (make_pool(verification_state="unknown"), "not verified"),
        (make_pool(source_record_id=""), "record ID"),
        (make_pool(available_player_ids=("player-other",)), "not listed"),
        (make_pool(retrieved_at=datetime(2026, 12, 7, 10, tzinfo=UTC)), "stale"),
        (make_pool(provider_user_id="another-user"), "identity"),
        (make_pool(provider_league_id="another-league"), "identity"),
        (make_pool(owner_id="another-tenant"), "scope"),
        (make_pool(available_player_ids=("player-add", "player-add")), "duplicated"),
    ],
)
def test_untrusted_or_incomplete_pool_fails_closed(session, pool, reason):
    result = evaluate(session, pool=pool)
    assert result.status == "block"
    assert any(reason in item for item in result.reasons)


def test_add_already_on_roster_is_blocked(session):
    session.add(
        LeagueRosterPlayerRow(
            owner_id="tenant-a",
            provider="yahoo",
            provider_user_id="yahoo-user-1",
            provider_league_id="league-a",
            season=2026,
            canonical_player_id="player-add",
            position="RB",
            eligible_positions=["RB"],
            verification_state="verified",
            source_provider="yahoo",
            source_record_id="yahoo-player-add",
            retrieved_at=datetime(2026, 12, 7, 12, tzinfo=UTC),
        )
    )
    session.flush()
    result = evaluate(session)
    assert result.status == "block"
    assert any("already on" in item for item in result.reasons)


def test_drop_must_belong_to_this_verified_team_roster(session):
    result = evaluate(session, drop_player_id="someone-else")
    assert result.status == "block"
    assert any("not on this team's" in item for item in result.reasons)


def test_roster_and_pool_must_be_fresh(session):
    result = evaluate(
        session,
        now=datetime(2026, 12, 7, 13, tzinfo=UTC),
    )
    assert result.status == "block"
    assert any("pool snapshot is stale" in item for item in result.reasons)
    assert any("roster snapshot is stale" in item for item in result.reasons)


def test_missing_verified_league_profile_blocks_move(session):
    session.query(LeagueProfileRow).delete()
    session.flush()
    result = evaluate(session)
    assert result.status == "block"
    assert any("verified league truth" in item for item in result.reasons)


def test_duplicate_add_and_drop_ids_are_rejected(session):
    with pytest.raises(ValueError, match="distinct"):
        evaluate(session, drop_player_id="player-add")
