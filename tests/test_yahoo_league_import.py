from datetime import UTC, datetime

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.db.base import Base
from app.db.models import LeagueProfileRow
from app.services.yahoo_league_import import import_yahoo_league_snapshot


@pytest.fixture
def session():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        yield db
        db.rollback()
    engine.dispose()


@pytest.fixture
def yahoo_payload():
    return {
        "fantasy_content": {
            "league": [
                {
                    "league_key": "470.l.131831",
                    "league_id": "131831",
                    "name": "Return of the Masters",
                    "season": "2026",
                },
                {
                    "settings": {
                        "roster_positions": {
                            "roster_position": [
                                {"position": "QB", "count": 1},
                                {"position": "WR", "count": 2},
                                {"position": "RB", "count": 2},
                                {"position": "TE", "count": 1},
                                {"position": "W/R/T", "count": 1},
                                {"position": "K", "count": 1},
                                {"position": "DEF", "count": 1},
                                {"position": "BN", "count": 6},
                                {"position": "IR", "count": 2},
                            ]
                        },
                        "scoring_type": "head",
                        "stat_categories": {
                            "stats": [
                                {
                                    "stat": {
                                        "stat_id": "4",
                                        "name": "Passing Yards",
                                    },
                                    "value": "0.04",
                                }
                            ]
                        },
                        "num_teams": "12",
                        "playoff_start_week": "15",
                        "num_playoff_teams": "6",
                        "uses_playoff_reseeding": "1",
                    }
                },
            ]
        }
    }


def test_import_persists_unverified_snapshot_as_partial(session, yahoo_payload):
    row = import_yahoo_league_snapshot(
        session,
        owner_id="dna-user-1",
        provider_user_id="yahoo-user-1",
        payload=yahoo_payload,
        retrieved_at=datetime(2026, 12, 1, 12, tzinfo=UTC),
        provider_team_id="8",
    )
    assert row.provider == "yahoo"
    assert row.owner_id == "dna-user-1"
    assert row.provider_league_id == "131831"
    assert row.provider_team_id == "8"
    assert row.verification_state == "partial"
    assert row.configuration["_dna"]["field_states"]["roster_positions"] == "unknown"


def test_import_never_crosses_tenant_boundaries(session, yahoo_payload):
    first = import_yahoo_league_snapshot(
        session,
        owner_id="dna-user-1",
        provider_user_id="yahoo-user-1",
        payload=yahoo_payload,
        retrieved_at=datetime(2026, 12, 1, 12, tzinfo=UTC),
    )
    second = import_yahoo_league_snapshot(
        session,
        owner_id="dna-user-2",
        provider_user_id="yahoo-user-2",
        payload=yahoo_payload,
        retrieved_at=datetime(2026, 12, 1, 12, tzinfo=UTC),
    )
    rows = session.query(LeagueProfileRow).filter_by(provider_league_id="131831").all()
    assert len(rows) == 2
    assert first.owner_id != second.owner_id


def test_import_marks_incomplete_league_truth_as_partial(session):
    payload = {
        "fantasy_content": {
            "league": [
                {
                    "league_key": "470.l.131831",
                    "league_id": "131831",
                    "name": "Return of the Masters",
                    "season": "2026",
                },
                {"settings": {"num_teams": "12"}},
            ]
        }
    }
    row = import_yahoo_league_snapshot(
        session,
        owner_id="dna-user-1",
        provider_user_id="yahoo-user-1",
        payload=payload,
        retrieved_at=datetime(2026, 12, 1, 12, tzinfo=UTC),
    )
    assert row.verification_state == "partial"
    assert row.configuration["_dna"]["field_states"]["roster_positions"] == "unknown"



def test_authenticated_import_with_missing_required_settings_stays_partial(session):
    from app.services.yahoo_league_import import import_authenticated_yahoo_league_snapshot

    incomplete_payload = {
        "fantasy_content": {
            "league": [
                {
                    "league_key": "470.l.131831",
                    "league_id": "131831",
                    "name": "Return of the Masters",
                    "season": "2026",
                },
                {"settings": {"num_teams": "12"}},
            ]
        }
    }
    row = import_authenticated_yahoo_league_snapshot(
        session,
        owner_id="dna-user-1",
        authenticated_owner_id="dna-user-1",
        provider_user_id="yahoo-user-1",
        authenticated_provider_user_id="yahoo-user-1",
        league_ref={
            "league_key": "470.l.131831",
            "league_id": "131831",
            "season": "2026",
        },
        provider_team_id="8",
        payload=incomplete_payload,
        retrieved_at=datetime(2026, 12, 1, 12, tzinfo=UTC),
    )

    assert row.verification_state == "partial"


def test_authenticated_import_rejects_mismatched_oauth_owner(session, yahoo_payload):
    from app.services.yahoo_league_import import import_authenticated_yahoo_league_snapshot

    with pytest.raises(ValueError, match="authenticated owner does not match"):
        import_authenticated_yahoo_league_snapshot(
            session,
            owner_id="dna-user-1",
            authenticated_owner_id="dna-user-2",
            provider_user_id="yahoo-user-1",
            authenticated_provider_user_id="yahoo-user-1",
            league_ref={
                "league_key": "470.l.131831",
                "league_id": "131831",
                "season": "2026",
            },
            provider_team_id="8",
            payload=yahoo_payload,
            retrieved_at=datetime(2026, 12, 1, 12, tzinfo=UTC),
        )


def test_authenticated_import_rejects_mismatched_yahoo_identity(session, yahoo_payload):
    from app.services.yahoo_league_import import import_authenticated_yahoo_league_snapshot

    with pytest.raises(ValueError, match="authenticated Yahoo identity"):
        import_authenticated_yahoo_league_snapshot(
            session,
            owner_id="dna-user-1",
            authenticated_owner_id="dna-user-1",
            provider_user_id="yahoo-user-1",
            authenticated_provider_user_id="yahoo-user-2",
            league_ref={
                "league_key": "470.l.131831",
                "league_id": "131831",
                "season": "2026",
            },
            provider_team_id="8",
            payload=yahoo_payload,
            retrieved_at=datetime(2026, 12, 1, 12, tzinfo=UTC),
        )

def test_authenticated_import_rejects_league_reference_key_mismatch(session, yahoo_payload):
    from app.services.yahoo_league_import import import_authenticated_yahoo_league_snapshot

    with pytest.raises(ValueError, match="league key and ID do not match"):
        import_authenticated_yahoo_league_snapshot(
            session,
            owner_id="dna-user-1",
            authenticated_owner_id="dna-user-1",
            provider_user_id="yahoo-user-1",
            authenticated_provider_user_id="yahoo-user-1",
            league_ref={
                "league_key": "470.l.999999",
                "league_id": "131831",
                "season": "2026",
            },
            provider_team_id="8",
            payload=yahoo_payload,
            retrieved_at=datetime(2026, 12, 1, 12, tzinfo=UTC),
        )


def test_authenticated_import_rejects_settings_season_mismatch(session, yahoo_payload):
    from app.services.yahoo_league_import import import_authenticated_yahoo_league_snapshot

    with pytest.raises(ValueError, match="season does not match"):
        import_authenticated_yahoo_league_snapshot(
            session,
            owner_id="dna-user-1",
            authenticated_owner_id="dna-user-1",
            provider_user_id="yahoo-user-1",
            authenticated_provider_user_id="yahoo-user-1",
            league_ref={
                "league_key": "470.l.131831",
                "league_id": "131831",
                "season": "2025",
            },
            provider_team_id="8",
            payload=yahoo_payload,
            retrieved_at=datetime(2026, 12, 1, 12, tzinfo=UTC),
        )


def test_authenticated_import_rejects_future_retrieval_timestamp(session, yahoo_payload):
    from datetime import timedelta

    from app.services.yahoo_league_import import import_authenticated_yahoo_league_snapshot

    with pytest.raises(ValueError, match="timestamp is in the future"):
        import_authenticated_yahoo_league_snapshot(
            session,
            owner_id="dna-user-1",
            authenticated_owner_id="dna-user-1",
            provider_user_id="yahoo-user-1",
            authenticated_provider_user_id="yahoo-user-1",
            league_ref={
                "league_key": "470.l.131831",
                "league_id": "131831",
                "season": "2026",
            },
            provider_team_id="8",
            payload=yahoo_payload,
            retrieved_at=datetime.now(UTC) + timedelta(days=1),
        )

def test_authenticated_import_without_owned_team_remains_partial(session, yahoo_payload):
    from app.services.yahoo_league_import import import_authenticated_yahoo_league_snapshot

    row = import_authenticated_yahoo_league_snapshot(
        session,
        owner_id="dna-user-1",
        authenticated_owner_id="dna-user-1",
        provider_user_id="yahoo-user-1",
        authenticated_provider_user_id="yahoo-user-1",
        league_ref={
            "league_key": "470.l.131831",
            "league_id": "131831",
            "season": "2026",
        },
        provider_team_id=None,
        payload=yahoo_payload,
        retrieved_at=datetime(2026, 12, 1, 12, tzinfo=UTC),
    )

    assert row.verification_state == "partial"
    assert row.provider_team_id is None


def test_authenticated_import_rejects_invalid_roster_slot_count(session, yahoo_payload):
    from copy import deepcopy

    from app.services.yahoo_league_import import import_authenticated_yahoo_league_snapshot

    invalid_payload = deepcopy(yahoo_payload)
    invalid_payload["fantasy_content"]["league"][1]["settings"]["roster_positions"][
        "roster_position"
    ][0]["count"] = "0"

    with pytest.raises(ValueError, match="roster-position configuration"):
        import_authenticated_yahoo_league_snapshot(
            session,
            owner_id="dna-user-1",
            authenticated_owner_id="dna-user-1",
            provider_user_id="yahoo-user-1",
            authenticated_provider_user_id="yahoo-user-1",
            league_ref={
                "league_key": "470.l.131831",
                "league_id": "131831",
                "season": "2026",
            },
            provider_team_id="8",
            payload=invalid_payload,
            retrieved_at=datetime(2026, 12, 1, 12, tzinfo=UTC),
        )

