from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.db.base import Base
from app.db.models import LeagueProfileRow, LeagueRosterPlayerRow
from app.services.roster_eligibility import (
    evaluate_lineup_eligibility,
    is_lineup_slot_configured,
    persist_authenticated_yahoo_roster,
)
from app.services.yahoo_roster import YahooRosterPlayer

NOW = datetime(2026, 12, 7, 12, tzinfo=UTC)


@pytest.fixture
def session():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        yield db
    engine.dispose()


def add_roster_player(
    session,
    *,
    owner_id="alice",
    league_id="league-a",
    player_id="nfl:player:1",
    eligible_positions=None,
    verification_state="verified",
    retrieved_at=NOW,
):
    positions = eligible_positions or ["WR", "W/R/T"]
    profile = session.scalar(
        select(LeagueProfileRow).where(
            LeagueProfileRow.owner_id == owner_id,
            LeagueProfileRow.provider == "yahoo",
            LeagueProfileRow.provider_league_id == league_id,
            LeagueProfileRow.season == 2026,
        )
    )
    if profile is None:
        session.add(
            LeagueProfileRow(
                owner_id=owner_id,
                provider="yahoo",
                provider_user_id=f"yahoo-user-{owner_id}",
                provider_league_id=league_id,
                provider_team_id=f"team-{owner_id}",
                season=2026,
                configuration={"roster_positions": {
                    "QB": 1, "RB": 1, "WR": 1, "TE": 1,
                    "W/R/T": 1, "Q/W/R/T": 1, "K": 1, "DEF": 1,
                }},
                configuration_hash="a" * 64,
                verification_state="verified",
                retrieved_at=NOW,
            )
        )
        session.flush()
    session.add(
        LeagueRosterPlayerRow(
            owner_id=owner_id,
            provider="yahoo",
            provider_user_id=f"yahoo-user-{owner_id}",
            provider_league_id=league_id,
            season=2026,
            canonical_player_id=player_id,
            position=positions[0],
            eligible_positions=positions,
            verification_state=verification_state,
            source_provider="yahoo",
            source_record_id=f"roster:{player_id}",
            retrieved_at=retrieved_at,
        )
    )
    session.flush()


def evaluate(
    session,
    *,
    owner_id="alice",
    league_id="league-a",
    player_id="nfl:player:1",
    slot="FLEX",
):
    return evaluate_lineup_eligibility(
        session,
        owner_id=owner_id,
        provider="yahoo",
        league_id=league_id,
        season=2026,
        player_ids=[player_id],
        lineup_slot=slot,
        now=NOW,
    )[player_id]


def test_verified_provider_roster_eligibility_allows_flex_slot(session):
    add_roster_player(session)
    result = evaluate(session)

    assert result["status"] == "allow"
    assert result["required_provider_slot"] == "W/R/T"
    assert result["verified_position"] == "WR"


def test_client_cannot_claim_a_player_is_eligible_for_an_unlisted_slot(session):
    add_roster_player(session, eligible_positions=["WR", "W/R/T"])
    result = evaluate(session, slot="QB")

    assert result["status"] == "block"
    assert "player is not eligible for lineup slot QB" in result["reasons"]


def test_missing_or_unverified_roster_snapshot_blocks(session):
    add_roster_player(session, verification_state="unknown")
    result = evaluate(session)

    assert result["status"] == "block"
    assert "roster eligibility is not verified" in result["reasons"]


def test_stale_roster_eligibility_snapshot_blocks(session):
    add_roster_player(session, retrieved_at=NOW - timedelta(hours=7))
    result = evaluate(session)

    assert result["status"] == "block"
    assert "roster eligibility snapshot is stale or future-dated" in result["reasons"]


@pytest.mark.parametrize(
    ("owner_id", "league_id"),
    [("bob", "league-a"), ("alice", "league-b")],
)
def test_roster_eligibility_never_crosses_owner_or_league(session, owner_id, league_id):
    add_roster_player(session, owner_id="alice", league_id="league-a")
    result = evaluate(session, owner_id=owner_id, league_id=league_id)

    assert result["status"] == "block"
    assert "player is not present in the authenticated league roster snapshot" in result["reasons"]


def test_authenticated_roster_refresh_removes_players_no_longer_on_team(session):
    profile = LeagueProfileRow(
        owner_id="alice",
        provider="yahoo",
        provider_user_id="yahoo-user-alice",
        provider_league_id="league-a",
        provider_team_id="team-a",
        season=2026,
        configuration={"roster": {"WR": 2}},
        configuration_hash="a" * 64,
        verification_state="verified",
        retrieved_at=NOW,
    )
    session.add(profile)
    session.flush()
    first_snapshot = [
        YahooRosterPlayer(
            provider_player_id="yahoo-1",
            canonical_player_id="nfl:player:1",
            full_name="Receiver One",
            position="WR",
            eligible_positions=("WR", "W/R/T"),
            eligibility_state="provider_observed_unverified",
        ),
        YahooRosterPlayer(
            provider_player_id="yahoo-2",
            canonical_player_id="nfl:player:2",
            full_name="Receiver Two",
            position="WR",
            eligible_positions=("WR", "W/R/T"),
            eligibility_state="provider_observed_unverified",
        ),
    ]
    persist_authenticated_yahoo_roster(
        session,
        owner_id="alice",
        profile=profile,
        players=first_snapshot,
        retrieved_at=NOW,
    )
    assert evaluate(session, player_id="nfl:player:2", slot="WR")["status"] == "allow"

    persist_authenticated_yahoo_roster(
        session,
        owner_id="alice",
        profile=profile,
        players=first_snapshot[:1],
        retrieved_at=NOW + timedelta(minutes=1),
    )
    result = evaluate_lineup_eligibility(
        session,
        owner_id="alice",
        provider="yahoo",
        league_id="league-a",
        season=2026,
        player_ids=["nfl:player:2"],
        lineup_slot="WR",
        now=NOW + timedelta(minutes=1),
    )

    assert result["nfl:player:2"]["status"] == "block"
    assert (
        "player is not present in the authenticated league roster snapshot"
        in result["nfl:player:2"]["reasons"]
    )


def test_requested_slot_must_exist_in_verified_league_settings():
    configuration = {
        "roster_positions": [
            {"position": "QB", "count": 1},
            {"position": "W/R/T", "count": 1},
        ]
    }

    assert is_lineup_slot_configured(configuration, "FLEX")
    assert is_lineup_slot_configured(configuration, "QB")
    assert not is_lineup_slot_configured(configuration, "K")
    assert not is_lineup_slot_configured(
        {"roster_positions": [{"position": "K", "count": None}]}, "K"
    )


@pytest.mark.parametrize("position", ["QB", "RB", "WR", "TE"])
def test_superflex_accepts_each_eligible_skill_position(session, position):
    player_id = f"nfl:player:superflex-{position.lower()}"
    add_roster_player(session, player_id=player_id, eligible_positions=[position])

    result = evaluate(session, player_id=player_id, slot="SUPERFLEX")

    assert result["status"] == "allow"
    assert result["required_provider_slot"] == "Q/W/R/T"


@pytest.mark.parametrize("position", ["K", "DEF"])
def test_superflex_rejects_kicker_and_defense_positions(session, position):
    player_id = f"nfl:player:superflex-{position.lower()}"
    add_roster_player(session, player_id=player_id, eligible_positions=[position])

    result = evaluate(session, player_id=player_id, slot="SUPERFLEX")

    assert result["status"] == "block"
    assert "player is not eligible for lineup slot SUPERFLEX" in result["reasons"]


def test_superflex_must_be_configured_as_a_league_roster_slot():
    configuration = {
        "roster_positions": [
            {"position": "QB", "count": 1},
            {"position": "Q/W/R/T", "count": 1},
        ]
    }

    assert is_lineup_slot_configured(configuration, "SUPERFLEX")
    assert not is_lineup_slot_configured(configuration, "K")


def test_missing_league_profile_blocks_even_when_roster_row_exists(session):
    add_roster_player(session)
    profile = session.scalar(select(LeagueProfileRow))
    session.delete(profile)
    session.flush()

    result = evaluate(session)

    assert result["status"] == "block"
    assert "verified league profile is missing" in result["reasons"]


def test_partial_league_profile_blocks_roster_eligibility(session):
    add_roster_player(session)
    profile = session.scalar(select(LeagueProfileRow))
    profile.verification_state = "partial"
    session.flush()

    result = evaluate(session)

    assert result["status"] == "block"
    assert "league profile is not verified" in result["reasons"]


def test_stale_league_profile_blocks_roster_eligibility(session):
    add_roster_player(session)
    profile = session.scalar(select(LeagueProfileRow))
    profile.retrieved_at = NOW - timedelta(days=8)
    session.flush()

    result = evaluate(session)

    assert result["status"] == "block"
    assert "league profile is stale or future-dated" in result["reasons"]


def test_provider_account_mismatch_blocks_roster_eligibility(session):
    add_roster_player(session)
    profile = session.scalar(select(LeagueProfileRow))
    profile.provider_user_id = "different-yahoo-account"
    session.flush()

    result = evaluate(session)

    assert result["status"] == "block"
    assert "roster provider account does not match verified league profile" in result["reasons"]


def test_unconfigured_league_slot_blocks_roster_eligibility(session):
    add_roster_player(session)
    profile = session.scalar(select(LeagueProfileRow))
    profile.configuration = {"roster_positions": [{"position": "QB", "count": 1}]}
    session.flush()

    result = evaluate(session, slot="WR")

    assert result["status"] == "block"
    assert "lineup slot WR is not configured in league settings" in result["reasons"]

def test_authenticated_roster_persistence_rejects_partial_league_profile(session):
    profile = LeagueProfileRow(
        owner_id="alice",
        provider="yahoo",
        provider_user_id="yahoo-user-alice",
        provider_league_id="league-a",
        provider_team_id="team-a",
        season=2026,
        configuration={"roster_positions": [{"position": "WR", "count": 1}]},
        configuration_hash="a" * 64,
        verification_state="partial",
        retrieved_at=NOW,
    )
    session.add(profile)
    session.flush()
    player = YahooRosterPlayer(
        provider_player_id="yahoo-1",
        canonical_player_id="nfl:player:1",
        full_name="Receiver One",
        position="WR",
        eligible_positions=("WR", "W/R/T"),
        eligibility_state="provider_observed_unverified",
    )

    with pytest.raises(ValueError, match="verified Yahoo league profile"):
        persist_authenticated_yahoo_roster(
            session,
            owner_id="alice",
            profile=profile,
            players=[player],
            retrieved_at=NOW,
        )

    assert session.scalars(select(LeagueRosterPlayerRow)).all() == []



def test_empty_authenticated_roster_refresh_does_not_erase_existing_snapshot(session):
    profile = LeagueProfileRow(
        owner_id="alice",
        provider="yahoo",
        provider_user_id="yahoo-user-alice",
        provider_league_id="league-a",
        provider_team_id="team-a",
        season=2026,
        configuration={"roster": {"WR": 1}},
        configuration_hash="a" * 64,
        verification_state="verified",
        retrieved_at=NOW,
    )
    session.add(profile)
    session.flush()
    existing = YahooRosterPlayer(
        provider_player_id="yahoo-1",
        canonical_player_id="nfl:player:1",
        full_name="Receiver One",
        position="WR",
        eligible_positions=("WR", "W/R/T"),
        eligibility_state="provider_observed_unverified",
    )
    persist_authenticated_yahoo_roster(
        session, owner_id="alice", profile=profile, players=[existing], retrieved_at=NOW
    )

    with pytest.raises(ValueError, match="roster snapshot cannot be empty"):
        persist_authenticated_yahoo_roster(
            session, owner_id="alice", profile=profile, players=[],
            retrieved_at=NOW + timedelta(minutes=1)
        )

    rows = session.scalars(select(LeagueRosterPlayerRow)).all()
    assert [row.canonical_player_id for row in rows] == ["nfl:player:1"]
