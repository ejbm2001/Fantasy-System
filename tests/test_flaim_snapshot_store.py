from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.db.base import Base
from app.db.models import FlaimYahooLeagueSnapshotRow
from app.db.session import get_db_session
from app.main import app
from app.schemas.identity import AuthenticatedUser
from app.services.auth import get_authenticated_user


@pytest.fixture
def session():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    with Session(engine, expire_on_commit=False) as db:
        yield db
        db.rollback()
    engine.dispose()


@pytest.fixture
def api_client(session):
    def override_user():
        return AuthenticatedUser(user_id="tenant-a")

    def override_session():
        yield session

    app.dependency_overrides[get_authenticated_user] = override_user
    app.dependency_overrides[get_db_session] = override_session
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.clear()


def snapshot(league_id="131831"):
    targets = {
        "131831": {"team_id": "8", "team_name": "BRUNO BOYS"},
        "1308208": {"team_id": "2", "team_name": "Orange Crush"},
    }
    target = targets[league_id]
    teams = [
        {
            "team_id": str(team_id),
            "team_name": f"Team {team_id}",
            "players": [
                {
                    "provider_player_id": f"player-{team_id}",
                    "name": f"Player {team_id}",
                    "position": "RB",
                    "lineup_slot": "BN",
                }
            ],
        }
        for team_id in range(1, 13)
    ]
    owned_players = next(
        team["players"] for team in teams if team["team_id"] == target["team_id"]
    )
    return {
        "provider": "yahoo",
        "bridge_source": "flaim_connected_yahoo",
        "source_authority": "connected_provider_read_unverified_by_dna",
        "verification_state": "imported_unverified",
        "read_only": True,
        "league_id": league_id,
        "league_key": f"470.l.{league_id}",
        "league_name": "Return of the Masters" if league_id == "131831" else "House of Pain",
        "season": 2026,
        "team_id": target["team_id"],
        "team_name": target["team_name"],
        "retrieved_at": "2026-12-18T11:00:00+00:00",
        "settings": {"numTeams": 12, "roster_positions": []},
        "owned_roster": owned_players,
        "all_teams_complete": True,
        "teams": teams,
        "available_players": [
            {
                "provider_player_id": "available-1",
                "name": "Available Player",
                "position": "WR",
                "acquisition_state": "free_agent",
            }
        ],
        "standings": [{"rank": 1}],
        "limitations": ["Read-only Flaim import; not authenticated Yahoo OAuth."],
    }


def test_upload_and_read_latest_snapshot_is_tenant_scoped(api_client, session):
    response = api_client.post(
        "/v1/yahoo/leagues/131831/flaim-snapshots",
        json={"snapshot": snapshot()},
    )
    assert response.status_code == 200
    receipt = response.json()
    assert receipt["provider_league_id"] == "131831"
    assert receipt["provider_team_id"] == "8"
    assert receipt["verification_state"] == "imported_unverified"
    assert receipt["read_only"] is True
    assert len(receipt["snapshot_sha256"]) == 64

    latest = api_client.get("/v1/yahoo/leagues/131831/flaim-snapshots/latest?season=2026")
    assert latest.status_code == 200
    body = latest.json()
    assert body["snapshot"]["league_id"] == "131831"
    assert body["source_authority"] == "connected_provider_read_unverified_by_dna"
    assert body["verification_state"] == "imported_unverified"
    assert session.scalar(select(FlaimYahooLeagueSnapshotRow)).owner_id == "tenant-a"


def test_upload_rejects_path_and_payload_league_mismatch(api_client, session):
    response = api_client.post(
        "/v1/yahoo/leagues/1308208/flaim-snapshots",
        json={"snapshot": snapshot("131831")},
    )
    assert response.status_code == 422
    assert session.scalars(select(FlaimYahooLeagueSnapshotRow)).all() == []


def test_upload_rejects_unknown_league_even_with_valid_shape(api_client, session):
    response = api_client.post(
        "/v1/yahoo/leagues/999999/flaim-snapshots",
        json={"snapshot": snapshot()},
    )
    assert response.status_code == 422
    assert session.scalars(select(FlaimYahooLeagueSnapshotRow)).all() == []


def test_upload_rejects_attempt_to_promote_flaim_data_to_verified(api_client, session):
    invalid = snapshot()
    invalid["verification_state"] = "verified"
    response = api_client.post(
        "/v1/yahoo/leagues/131831/flaim-snapshots",
        json={"snapshot": invalid},
    )
    assert response.status_code == 422
    assert session.scalars(select(FlaimYahooLeagueSnapshotRow)).all() == []


def test_upload_rejects_incomplete_or_conflicting_rosters(api_client, session):
    invalid = snapshot()
    invalid["teams"][0]["players"][0]["provider_player_id"] = (
        invalid["teams"][1]["players"][0]["provider_player_id"]
    )
    response = api_client.post(
        "/v1/yahoo/leagues/131831/flaim-snapshots",
        json={"snapshot": invalid},
    )
    assert response.status_code == 422
    assert session.scalars(select(FlaimYahooLeagueSnapshotRow)).all() == []


def test_latest_snapshot_is_not_visible_to_another_tenant(api_client):
    uploaded = api_client.post(
        "/v1/yahoo/leagues/131831/flaim-snapshots",
        json={"snapshot": snapshot()},
    )
    assert uploaded.status_code == 200

    app.dependency_overrides[get_authenticated_user] = lambda: AuthenticatedUser(
        user_id="tenant-b"
    )
    response = api_client.get("/v1/yahoo/leagues/131831/flaim-snapshots/latest?season=2026")
    assert response.status_code == 404


def test_house_of_pain_snapshot_uses_its_own_fixed_team_identity(api_client):
    response = api_client.post(
        "/v1/yahoo/leagues/1308208/flaim-snapshots",
        json={"snapshot": snapshot("1308208")},
    )
    assert response.status_code == 200
    assert response.json()["provider_team_id"] == "2"
    assert response.json()["provider_league_id"] == "1308208"
