from datetime import UTC, datetime

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.db.base import Base
from app.db.models import YahooTeamRosterPlayerRow, YahooTeamRosterSnapshotRow
from app.services.yahoo_roster import YahooRosterPlayer
from app.services.yahoo_team_rosters import (
    extract_yahoo_league_teams,
    extract_yahoo_roster_team_key,
    ingest_yahoo_league_team_rosters,
    persist_yahoo_team_roster_snapshot,
)

NOW = datetime(2026, 12, 18, 12, tzinfo=UTC)


@pytest.fixture
def session():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        yield db
    engine.dispose()


def team_payload():
    return {
        "fantasy_content": {
            "league": {
                "teams": {
                    "0": {"team": [{"team_key": "470.l.131831.t.8", "name": "BRUNO BOYS"}]},
                    "1": {"team": [{"team_key": "470.l.131831.t.9", "name": "Opponent"}]},
                }
            }
        }
    }


def test_extract_yahoo_league_teams_requires_exact_league_and_complete_team_count():
    teams = extract_yahoo_league_teams(
        team_payload(),
        league_key="470.l.131831",
        expected_team_count=2,
        authenticated_team_id="8",
    )
    assert [team.provider_team_id for team in teams] == ["8", "9"]
    assert teams[0].provider_team_key == "470.l.131831.t.8"


def test_team_directory_rejects_partial_team_list():
    payload = {"teams": [{"team_key": "470.l.131831.t.8"}]}
    with pytest.raises(ValueError, match="incomplete"):
        extract_yahoo_league_teams(
            payload,
            league_key="470.l.131831",
            expected_team_count=2,
            authenticated_team_id="8",
        )


def test_team_directory_rejects_mixed_league_team_key():
    payload = {
        "teams": [
            {"team_key": "470.l.131831.t.8"},
            {"team_key": "470.l.999999.t.9"},
        ]
    }
    with pytest.raises(ValueError, match="mismatched"):
        extract_yahoo_league_teams(
            payload,
            league_key="470.l.131831",
            expected_team_count=2,
            authenticated_team_id="8",
        )


def test_team_directory_requires_authenticated_team_exactly_once():
    with pytest.raises(ValueError, match="authenticated user's"):
        extract_yahoo_league_teams(
            team_payload(),
            league_key="470.l.131831",
            expected_team_count=2,
            authenticated_team_id="77",
        )


def test_team_directory_rejects_duplicate_team_identity():
    payload = {
        "teams": [
            {"team_key": "470.l.131831.t.8"},
            {"team_key": "470.l.131831.t.8"},
        ]
    }
    with pytest.raises(ValueError, match="duplicate"):
        extract_yahoo_league_teams(
            payload,
            league_key="470.l.131831",
            expected_team_count=2,
            authenticated_team_id="8",
        )


def player(provider_id: str, canonical_id: str) -> YahooRosterPlayer:
    return YahooRosterPlayer(
        provider_player_id=provider_id,
        canonical_player_id=canonical_id,
        full_name="Example Player",
        position="WR",
        eligible_positions=("WR", "W/R/T"),
        eligibility_state="provider_observed_unverified",
    )


def test_persists_separate_append_only_snapshots_for_different_teams(session):
    teams = extract_yahoo_league_teams(
        team_payload(),
        league_key="470.l.131831",
        expected_team_count=2,
        authenticated_team_id="8",
    )
    own = persist_yahoo_team_roster_snapshot(
        session,
        owner_id="tenant-a",
        provider_user_id="yahoo-user",
        provider_league_id="131831",
        season=2026,
        week=17,
        team=teams[0],
        players=[player("yahoo-123", "nfl:player:123")],
        source_record_id="yahoo:470.l.131831.t.8:2026-12-18T12:00:00Z",
        retrieved_at=NOW,
    )
    opponent = persist_yahoo_team_roster_snapshot(
        session,
        owner_id="tenant-a",
        provider_user_id="yahoo-user",
        provider_league_id="131831",
        season=2026,
        week=17,
        team=teams[1],
        players=[player("yahoo-123", "nfl:player:123")],
        source_record_id="yahoo:470.l.131831.t.9:2026-12-18T12:00:00Z",
        retrieved_at=NOW,
    )
    session.commit()

    snapshots = list(session.scalars(select(YahooTeamRosterSnapshotRow)).all())
    rows = list(session.scalars(select(YahooTeamRosterPlayerRow)).all())
    assert {row.provider_team_id for row in snapshots} == {"8", "9"}
    assert len(rows) == 2
    assert {row.snapshot_id for row in rows} == {own.id, opponent.id}
    assert all(row.owner_id == "tenant-a" for row in snapshots)
    assert all(row.completeness_state == "provider_response_parsed" for row in snapshots)
    assert all(row.eligibility_state == "provider_observed_unverified" for row in rows)
    assert all(snapshot.week == 17 for snapshot in snapshots)


def test_empty_or_duplicate_player_roster_is_rejected(session):
    teams = extract_yahoo_league_teams(
        team_payload(),
        league_key="470.l.131831",
        expected_team_count=2,
        authenticated_team_id="8",
    )
    kwargs = {
        "owner_id": "tenant-a",
        "provider_user_id": "yahoo-user",
        "provider_league_id": "131831",
        "season": 2026,
        "team": teams[0],
        "source_record_id": "yahoo:roster:empty",
        "retrieved_at": NOW,
    }
    with pytest.raises(ValueError, match="empty"):
        persist_yahoo_team_roster_snapshot(session, players=[], **kwargs)
    with pytest.raises(ValueError, match="duplicate"):
        persist_yahoo_team_roster_snapshot(
            session,
            players=[player("yahoo-123", "nfl:player:123"), player("yahoo-123", "nfl:player:456")],
            **kwargs,
        )


def test_snapshot_requires_timezone_aware_timestamp(session):
    teams = extract_yahoo_league_teams(
        team_payload(),
        league_key="470.l.131831",
        expected_team_count=2,
        authenticated_team_id="8",
    )
    with pytest.raises(ValueError, match="timezone"):
        persist_yahoo_team_roster_snapshot(
            session,
            owner_id="tenant-a",
            provider_user_id="yahoo-user",
            provider_league_id="131831",
            season=2026,
            team=teams[0],
            players=[player("yahoo-123", "nfl:player:123")],
            source_record_id="yahoo:roster:naive-time",
            retrieved_at=datetime(2026, 12, 18, 12),
        )



def test_roster_response_requires_one_exact_team_identity():
    assert (
        extract_yahoo_roster_team_key(
            {"fantasy_content": {"team": [{"team_key": "470.l.131831.t.8"}]}}
        )
        == "470.l.131831.t.8"
    )
    with pytest.raises(ValueError, match="exactly one"):
        extract_yahoo_roster_team_key({"players": [{"player_id": "1"}]})
    with pytest.raises(ValueError, match="exactly one"):
        extract_yahoo_roster_team_key(
            {
                "teams": [
                    {"team_key": "470.l.131831.t.8"},
                    {"team_key": "470.l.131831.t.9"},
                ]
            }
        )


def test_league_ingestion_validates_all_rosters_before_persisting(session):
    calls = []
    def fetch_roster(team):
        calls.append(team.provider_team_id)
        if team.provider_team_id == "9":
            return {"team": [{"team_key": "470.l.131831.t.999"}]}
        return {"team": [{"team_key": team.provider_team_key}]}

    with pytest.raises(ValueError, match="does not match requested"):
        ingest_yahoo_league_team_rosters(
            session,
            owner_id="tenant-a",
            provider_user_id="yahoo-user",
            provider_league_id="131831",
            season=2026,
            league_key="470.l.131831",
            expected_team_count=2,
            authenticated_team_id="8",
            fetch_team_directory=team_payload,
            fetch_team_roster=fetch_roster,
            parse_roster_players=lambda payload: [player("yahoo-123", "nfl:player:123")],
            retrieved_at=NOW,
        )
    assert calls == ["8", "9"]
    assert list(session.scalars(select(YahooTeamRosterSnapshotRow)).all()) == []


def test_league_ingestion_persists_only_after_every_roster_is_parsed(session):
    snapshots = ingest_yahoo_league_team_rosters(
        session,
        owner_id="tenant-a",
        provider_user_id="yahoo-user",
        provider_league_id="131831",
        season=2026,
        league_key="470.l.131831",
        expected_team_count=2,
        authenticated_team_id="8",
        fetch_team_directory=team_payload,
        fetch_team_roster=lambda team: {"team": [{"team_key": team.provider_team_key}]},
        parse_roster_players=lambda payload: [player("yahoo-123", "nfl:player:123")],
        retrieved_at=NOW,
    )
    assert len(snapshots) == 2
    assert len(list(session.scalars(select(YahooTeamRosterSnapshotRow)).all())) == 2
    assert {row.provider_team_id for row in snapshots} == {"8", "9"}



def test_league_ingestion_provider_failure_before_final_roster_writes_no_snapshots(session):
    calls = []

    def fetch_roster(team):
        calls.append(team.provider_team_id)
        if team.provider_team_id == "9":
            raise RuntimeError("simulated Yahoo provider outage")
        return {"team": [{"team_key": team.provider_team_key}]}

    with pytest.raises(RuntimeError, match="provider outage"):
        ingest_yahoo_league_team_rosters(
            session,
            owner_id="tenant-a",
            provider_user_id="yahoo-user",
            provider_league_id="131831",
            season=2026,
            league_key="470.l.131831",
            expected_team_count=2,
            authenticated_team_id="8",
            fetch_team_directory=team_payload,
            fetch_team_roster=fetch_roster,
            parse_roster_players=lambda payload: [player("yahoo-123", "nfl:player:123")],
            retrieved_at=NOW,
        )

    assert calls == ["8", "9"]
    assert list(session.scalars(select(YahooTeamRosterSnapshotRow)).all()) == []
