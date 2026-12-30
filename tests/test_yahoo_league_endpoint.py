from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.db.base import Base
from app.db.models import LeagueProfileRow, OAuthTokenRow
from app.db.session import get_db_session
from app.main import app
from app.schemas.identity import AuthenticatedUser
from app.services.auth import get_authenticated_user
from app.services.yahoo_api import YahooAPIError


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


def add_yahoo_token(session, *, owner_id="tenant-a", provider_user_id="yahoo-user-1"):
    session.add(
        OAuthTokenRow(
            owner_id=owner_id,
            provider="yahoo",
            provider_user_id=provider_user_id,
            access_token_ciphertext="encrypted-placeholder",
            refresh_token_ciphertext="encrypted-refresh-placeholder",
            token_type="Bearer",
            scopes=["openid"],
        )
    )
    session.commit()


def league_name(league_id):
    return {
        "131831": "Return of the Masters",
        "1308208": "House of Pain",
    }[league_id]


def configured_league_discovery():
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
                    "league_key": "470.l.1308208",
                    "league_id": "1308208",
                    "name": "House of Pain",
                    "season": "2026",
                },
            ]
        }
    }


def configured_team_discovery():
    return {
        "fantasy_content": {
            "team": [
                {"team_key": "470.l.131831.t.8"},
                {"team_key": "470.l.1308208.t.2"},
            ]
        }
    }


def league_payload(league_id="131831", season="2026"):
    return {
        "fantasy_content": {
            "league": [
                {
                    "league_key": f"470.l.{league_id}",
                    "league_id": league_id,
                    "name": league_name(league_id),
                    "season": season,
                },
                {
                    "settings": {
                        "roster_positions": {
                            "roster_position": [
                                {"position": "QB", "count": "1"},
                                {"position": "RB", "count": "2"},
                            ]
                        },
                        "scoring_type": "head",
                        "num_teams": "12",
                    }
                },
            ]
        }
    }


def test_import_rejects_token_owned_by_another_tenant(api_client, session, monkeypatch):
    add_yahoo_token(session, owner_id="tenant-b")

    def must_not_load(*args, **kwargs):
        pytest.fail("cross-tenant token lookup must not reach token decryption")

    monkeypatch.setattr("app.main.load_oauth_tokens", must_not_load)
    response = api_client.post("/v1/yahoo/leagues/import")

    assert response.status_code == 409
    assert response.json()["detail"] == "Yahoo account is not connected"
    assert session.scalars(select(LeagueProfileRow)).all() == []


def test_roster_rejects_profile_without_tenant_owned_token(
    api_client, session, monkeypatch
):
    session.add(
        LeagueProfileRow(
            owner_id="tenant-a",
            provider="yahoo",
            provider_user_id="yahoo-user-a",
            provider_league_id="131831",
            provider_team_id="8",
            season=2026,
            configuration={"roster": {"QB": 1}},
            configuration_hash="a" * 64,
            verification_state="partial",
            retrieved_at=datetime.now(UTC),
        )
    )
    session.commit()
    add_yahoo_token(session, owner_id="tenant-b", provider_user_id="yahoo-user-a")

    def must_not_refresh(*args, **kwargs):
        pytest.fail("another tenant's token must never be refreshed")

    def must_not_fetch(*args, **kwargs):
        pytest.fail("provider roster API must not be called without an owned token")

    monkeypatch.setattr("app.main.refresh_yahoo_access_token", must_not_refresh)
    monkeypatch.setattr("app.main.fetch_yahoo_team_roster", must_not_fetch)

    response = api_client.get(
        "/v1/leagues/yahoo/131831/roster?game_key=470&season=2026"
    )

    assert response.status_code == 409
    assert response.json()["detail"] == "A verified Yahoo league profile is required before roster retrieval"


def test_import_requires_one_connected_yahoo_account(api_client, session, monkeypatch):
    add_yahoo_token(session, provider_user_id="yahoo-user-1")
    add_yahoo_token(session, provider_user_id="yahoo-user-2")

    def must_not_load(*args, **kwargs):
        pytest.fail("ambiguous accounts must be rejected before token decryption")

    monkeypatch.setattr("app.main.load_oauth_tokens", must_not_load)
    response = api_client.post("/v1/yahoo/leagues/import")

    assert response.status_code == 409
    assert "Multiple Yahoo accounts" in response.json()["detail"]
    assert session.scalars(select(LeagueProfileRow)).all() == []


def test_import_discovers_league_and_owned_team_but_keeps_profile_partial(
    api_client, session, monkeypatch
):
    add_yahoo_token(session)
    monkeypatch.setattr(
        "app.main.load_oauth_tokens",
        lambda *args, **kwargs: {
            "access_token": "access-token",
            "refresh_token": "refresh-token",
            "expires_at": datetime.now(UTC) + timedelta(hours=1),
        },
    )
    monkeypatch.setattr(
        "app.main.fetch_yahoo_user_leagues",
        lambda *args, **kwargs: configured_league_discovery(),
    )
    monkeypatch.setattr(
        "app.main.fetch_yahoo_user_teams",
        lambda *args, **kwargs: configured_team_discovery(),
    )
    monkeypatch.setattr(
        "app.main.fetch_yahoo_league",
        lambda access_token, league_key, **kwargs: league_payload(league_key.rsplit(".", 1)[-1]),
    )

    response = api_client.post("/v1/yahoo/leagues/import")

    assert response.status_code == 200
    body = response.json()
    assert body["imported_count"] == 2
    assert [item["league_id"] for item in body["leagues"]] == ["131831", "1308208"]
    assert [item["team_id"] for item in body["leagues"]] == ["8", "2"]
    assert all(item["verification_state"] == "partial" for item in body["leagues"])
    profiles = {
        row.provider_league_id: row
        for row in session.scalars(select(LeagueProfileRow)).all()
    }
    assert set(profiles) == {"131831", "1308208"}
    assert all(row.owner_id == "tenant-a" for row in profiles.values())
    assert all(row.provider_user_id == "yahoo-user-1" for row in profiles.values())
    assert profiles["131831"].provider_team_id == "8"
    assert profiles["1308208"].provider_team_id == "2"
    assert all(row.verification_state == "partial" for row in profiles.values())


def test_import_without_configured_owned_teams_fails_closed(api_client, session, monkeypatch):
    add_yahoo_token(session)
    monkeypatch.setattr(
        "app.main.load_oauth_tokens",
        lambda *args, **kwargs: {
            "access_token": "access-token",
            "refresh_token": "refresh-token",
            "expires_at": datetime.now(UTC) + timedelta(hours=1),
        },
    )
    monkeypatch.setattr(
        "app.main.fetch_yahoo_user_leagues",
        lambda *args, **kwargs: configured_league_discovery(),
    )
    monkeypatch.setattr(
        "app.main.fetch_yahoo_user_teams",
        lambda *args, **kwargs: {"fantasy_content": {"team": []}},
    )
    monkeypatch.setattr(
        "app.main.fetch_yahoo_league",
        lambda *args, **kwargs: league_payload(),
    )

    response = api_client.post("/v1/yahoo/leagues/import")

    assert response.status_code == 502
    assert "no unverified data was promoted" in response.json()["detail"]
    assert session.scalars(select(LeagueProfileRow)).all() == []


def test_concurrent_duplicate_import_returns_conflict_and_rolls_back(
    api_client, session, monkeypatch
):
    from sqlalchemy.exc import IntegrityError

    add_yahoo_token(session)
    monkeypatch.setattr(
        "app.main.load_oauth_tokens",
        lambda *args, **kwargs: {
            "access_token": "access-token",
            "refresh_token": "refresh-token",
            "expires_at": datetime.now(UTC) + timedelta(hours=1),
        },
    )
    monkeypatch.setattr(
        "app.main.fetch_yahoo_user_leagues",
        lambda *args, **kwargs: configured_league_discovery(),
    )
    monkeypatch.setattr(
        "app.main.fetch_yahoo_user_teams",
        lambda *args, **kwargs: configured_team_discovery(),
    )
    monkeypatch.setattr(
        "app.main.fetch_yahoo_league",
        lambda *args, **kwargs: {"fantasy_content": {"league": []}},
    )

    def simulate_concurrent_unique_conflict(*args, **kwargs):
        raise IntegrityError("insert league profile", {}, Exception("unique conflict"))

    monkeypatch.setattr(
        "app.main.import_authenticated_yahoo_league_snapshot",
        simulate_concurrent_unique_conflict,
    )

    response = api_client.post("/v1/yahoo/leagues/import")

    assert response.status_code == 409
    assert "another update" in response.json()["detail"]
    assert session.scalars(select(LeagueProfileRow)).all() == []


def test_import_provider_failure_rolls_back_and_hides_provider_details(
    api_client, session, monkeypatch
):
    add_yahoo_token(session)
    monkeypatch.setattr(
        "app.main.load_oauth_tokens",
        lambda *args, **kwargs: {
            "access_token": "access-token",
            "refresh_token": "refresh-token",
            "expires_at": datetime.now(UTC) + timedelta(hours=1),
        },
    )

    def provider_failure(*args, **kwargs):
        raise YahooAPIError("private upstream diagnostic")

    monkeypatch.setattr("app.main.fetch_yahoo_user_leagues", provider_failure)
    response = api_client.post("/v1/yahoo/leagues/import")

    assert response.status_code == 502
    assert "private upstream diagnostic" not in response.text
    assert session.scalars(select(LeagueProfileRow)).all() == []


def test_import_refreshes_expired_access_token_before_discovery(api_client, session, monkeypatch):
    add_yahoo_token(session)
    monkeypatch.setattr(
        "app.main.load_oauth_tokens",
        lambda *args, **kwargs: {
            "access_token": "expired-access",
            "refresh_token": "refresh-token",
            "expires_at": datetime.now(UTC) - timedelta(minutes=1),
        },
    )
    refresh_calls = []

    def refresh(session_arg, *, owner_id, provider_user_id, settings):
        refresh_calls.append((owner_id, provider_user_id))
        return {
            "access_token": "fresh-access",
            "refresh_token": "rotated-refresh",
            "expires_at": datetime.now(UTC) + timedelta(hours=1),
        }

    monkeypatch.setattr("app.main.refresh_yahoo_access_token", refresh)
    league_calls = []
    monkeypatch.setattr(
        "app.main.fetch_yahoo_user_leagues",
        lambda access_token, **kwargs: (
            league_calls.append(access_token) or configured_league_discovery()
        ),
    )
    monkeypatch.setattr(
        "app.main.fetch_yahoo_user_teams",
        lambda *args, **kwargs: configured_team_discovery(),
    )
    monkeypatch.setattr(
        "app.main.fetch_yahoo_league",
        lambda access_token, league_key, **kwargs: league_payload(league_key.rsplit(".", 1)[-1]),
    )

    response = api_client.post("/v1/yahoo/leagues/import")

    assert response.status_code == 200
    assert response.json()["imported_count"] == 2
    assert refresh_calls == [("tenant-a", "yahoo-user-1")]
    assert league_calls == ["fresh-access"]



def test_import_promotes_complete_authenticated_league_profile(api_client, session, monkeypatch):
    add_yahoo_token(session)
    monkeypatch.setattr(
        "app.main.load_oauth_tokens",
        lambda *args, **kwargs: {
            "access_token": "access-token",
            "refresh_token": "refresh-token",
            "expires_at": datetime.now(UTC) + timedelta(hours=1),
        },
    )
    monkeypatch.setattr(
        "app.main.fetch_yahoo_user_leagues",
        lambda *args, **kwargs: configured_league_discovery(),
    )
    monkeypatch.setattr(
        "app.main.fetch_yahoo_user_teams",
        lambda *args, **kwargs: configured_team_discovery(),
    )
    complete_payload = {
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
                                {"position": "QB", "count": "1"},
                                {"position": "RB", "count": "2"},
                                {"position": "WR", "count": "2"},
                                {"position": "TE", "count": "1"},
                                {"position": "W/R/T", "count": "1"},
                                {"position": "K", "count": "1"},
                                {"position": "DEF", "count": "1"},
                            ]
                        },
                        "scoring_type": "head",
                        "scoring_categories": {
                            "stat": [
                                {"stat_id": " passing_yards", "name": "Passing Yards", "value": "0.04"},
                                {"stat_id": "passing_touchdowns", "name": "Passing TD", "value": "6"},
                            ]
                        },
                        "num_teams": "12",
                        "playoff_start_week": "15",
                        "num_playoff_teams": "6",
                        "uses_playoff_reseeding": "1",
                    },
                },
            ]
        }
    }
    def complete_payload_for(access_token, league_key, **kwargs):
        league_id = league_key.rsplit(".", 1)[-1]
        payload = {
            "fantasy_content": {
                "league": [
                    {
                        "league_key": league_key,
                        "league_id": league_id,
                        "name": league_name(league_id),
                        "season": "2026",
                    },
                    complete_payload["fantasy_content"]["league"][1],
                ]
            }
        }
        return payload

    monkeypatch.setattr(
        "app.main.fetch_yahoo_league",
        complete_payload_for,
    )

    response = api_client.post("/v1/yahoo/leagues/import")

    assert response.status_code == 200
    body = response.json()
    assert body["verification_state"] == "verified"
    assert body["imported_count"] == 2
    assert all(item["verification_state"] == "verified" for item in body["leagues"])
    profiles = {
        row.provider_league_id: row
        for row in session.scalars(select(LeagueProfileRow)).all()
    }
    assert set(profiles) == {"131831", "1308208"}
    masters = profiles["131831"]
    house = profiles["1308208"]
    assert masters.verification_state == house.verification_state == "verified"
    assert masters.provider_team_id == "8"
    assert house.provider_team_id == "2"
    assert masters.configuration["_dna"]["field_states"]["playoff_start_week"] == "verified"
    assert masters.configuration["_dna"]["team_key"] == "470.l.131831.t.8"
    assert house.configuration["_dna"]["team_key"] == "470.l.1308208.t.2"


def test_public_league_repository_cannot_self_assert_verified_profile(session):
    from app.db.repositories import store_league_profile

    with pytest.raises(ValueError, match="authenticated provider verification"):
        store_league_profile(
            session,
            owner_id="tenant-a",
            provider="yahoo",
            provider_user_id="yahoo-user-1",
            provider_league_id="131831",
            provider_team_id="8",
            season=2026,
            configuration={"roster_positions": [{"position": "QB", "count": 1}]},
            verification_state="verified",
            retrieved_at=datetime.now(UTC),
        )


def test_import_rejects_token_without_expiry_before_provider_call(api_client, session, monkeypatch):
    add_yahoo_token(session)
    monkeypatch.setattr(
        "app.main.load_oauth_tokens",
        lambda *args, **kwargs: {"access_token": "token-without-expiry"},
    )
    monkeypatch.setattr(
        "app.main.fetch_yahoo_user_leagues",
        lambda *args, **kwargs: pytest.fail("token without expiry must fail before provider call"),
    )
    response = api_client.post("/v1/yahoo/leagues/import")
    assert response.status_code == 409
    assert response.json()["detail"] == (
        "Yahoo access-token expiry is missing; reconnect the account"
    )
    assert session.scalars(select(LeagueProfileRow)).all() == []


def test_import_rejects_refresh_response_without_expiry(api_client, session, monkeypatch):
    add_yahoo_token(session)
    monkeypatch.setattr(
        "app.main.load_oauth_tokens",
        lambda *args, **kwargs: {
            "access_token": "expired-access",
            "refresh_token": "refresh-token",
            "expires_at": datetime.now(UTC) - timedelta(minutes=1),
        },
    )
    monkeypatch.setattr(
        "app.main.refresh_yahoo_access_token",
        lambda *args, **kwargs: {"access_token": "refreshed-without-expiry"},
    )
    monkeypatch.setattr(
        "app.main.fetch_yahoo_user_leagues",
        lambda *args, **kwargs: pytest.fail("unbounded token must not reach Yahoo API"),
    )
    response = api_client.post("/v1/yahoo/leagues/import")
    assert response.status_code == 409
    assert response.json()["detail"] == (
        "Yahoo refresh did not return a valid token expiry; reconnect the account"
    )
