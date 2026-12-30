from datetime import UTC, datetime, timedelta

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.core.config import Settings
from app.db.base import Base
from app.db.models import LeagueProfileRow, LeagueRosterPlayerRow, NFLPlayerRow
from app.db.repositories import store_authenticated_yahoo_league_profile
from app.db.session import get_db_session
from app.main import app
from app.services import auth

SECRET = "test-only-secret-that-is-at-least-32-characters-long"
NOW = datetime(2026, 12, 1, 12, tzinfo=UTC)


@pytest.fixture
def database_session():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        yield session
    engine.dispose()


@pytest.fixture
def client(database_session, monkeypatch):
    monkeypatch.setattr(
        auth,
        "get_settings",
        lambda: Settings(jwt_secret=SECRET, jwt_issuer="dna-auth", jwt_audience="dna-api"),
    )

    def override_session():
        yield database_session

    app.dependency_overrides[get_db_session] = override_session
    yield TestClient(app)
    app.dependency_overrides.clear()


def make_token(subject: str) -> str:
    now = datetime.now(UTC)
    return jwt.encode(
        {
            "sub": subject,
            "iss": "dna-auth",
            "aud": "dna-api",
            "iat": now,
            "exp": now + timedelta(minutes=5),
        },
        SECRET,
        algorithm="HS256",
    )


def seed_yahoo_profile(session: Session, owner: str = "alice") -> None:
    session.add_all([
        NFLPlayerRow(
            canonical_player_id="nfl:player:1",
            full_name="Canonical Receiver",
            position="WR",
            current_team="KC",
            roster_status="active",
            source_provider="nflverse",
            source_record_id="nflverse:player:1",
            retrieved_at=NOW,
        ),
        NFLPlayerRow(
            canonical_player_id="nfl:player:2",
            full_name="Canonical Opponent Receiver",
            position="WR",
            current_team="BUF",
            roster_status="active",
            source_provider="nflverse",
            source_record_id="nflverse:player:2",
            retrieved_at=NOW,
        ),
    ])
    from app.services.player_identity import register_player_crosswalk

    register_player_crosswalk(
        session,
        provider="yahoo",
        provider_player_id="yahoo-123",
        canonical_player_id="nfl:player:1",
    )
    register_player_crosswalk(
        session,
        provider="yahoo",
        provider_player_id="yahoo-456",
        canonical_player_id="nfl:player:2",
    )
    store_authenticated_yahoo_league_profile(
        session,
        owner_id=owner,
        authenticated_owner_id=owner,
        provider_user_id="yahoo-user-1",
        authenticated_provider_user_id="yahoo-user-1",
        provider_league_id="131831",
        provider_team_id="8",
        league_key="470.l.131831",
        team_key="470.l.131831.t.8",
        season=2026,
        configuration={
            "roster_positions": [{"position": "WR", "count": 2}],
            "num_teams": 2,
            "_dna": {
                "league_key": "470.l.131831",
                "team_key": "470.l.131831.t.8",
            },
        },
        retrieved_at=datetime.now(UTC),
    )
    session.commit()


def test_yahoo_roster_api_uses_tenant_token_and_canonical_crosswalk(
    client, database_session, monkeypatch
):
    from app import main

    seed_yahoo_profile(database_session)
    calls = []

    monkeypatch.setattr(
        main,
        "load_oauth_tokens",
        lambda session, **kwargs: {
            "access_token": "tenant-private-token",
            "expires_at": datetime.now(UTC) + timedelta(hours=1),
        },
    )

    def fake_fetch(token, league_key, team_id):
        calls.append((token, league_key, team_id))
        return {
            "players": {
                "player": [
                    {
                        "player_id": "yahoo-123",
                        "name": {"full": "Different Yahoo Display Name"},
                        "display_position": "WR",
                        "eligible_positions": [{"position": "WR"}, {"position": "W/R/T"}],
                    }
                ]
            }
        }

    monkeypatch.setattr(main, "fetch_yahoo_team_roster", fake_fetch)
    response = client.get(
        "/v1/leagues/yahoo/131831/roster?season=2026&game_key=470&week=17",
        headers={"Authorization": f"Bearer {make_token('alice')}"},
    )

    assert response.status_code == 200
    assert calls == [("tenant-private-token", "470.l.131831", "8")]
    body = response.json()
    assert body["roster_identity_state"] == "canonical_crosswalk_resolved"
    assert body["eligibility_state"] == "verified"
    assert body["players"][0]["canonical_player_id"] == "nfl:player:1"
    assert body["players"][0]["eligible_positions"] == ["WR", "W/R/T"]
    assert body["players"][0]["eligibility_state"] == "verified"
    roster_row = database_session.query(LeagueRosterPlayerRow).one()
    assert roster_row.owner_id == "alice"
    assert roster_row.provider_league_id == "131831"
    assert roster_row.verification_state == "verified"


def test_yahoo_roster_api_rejects_unverified_profile_before_provider_call(
    client, database_session, monkeypatch
):
    from app import main

    seed_yahoo_profile(database_session)
    profile = database_session.query(LeagueProfileRow).one()
    profile.verification_state = "imported_unverified"
    database_session.commit()

    monkeypatch.setattr(
        main,
        "load_oauth_tokens",
        lambda session, **kwargs: pytest.fail("unverified league must fail before token access"),
    )
    monkeypatch.setattr(
        main,
        "fetch_yahoo_team_roster",
        lambda *args, **kwargs: pytest.fail("unverified league must not call Yahoo roster API"),
    )
    response = client.get(
        "/v1/leagues/yahoo/131831/roster?season=2026&game_key=470&week=17",
        headers={"Authorization": f"Bearer {make_token('alice')}"},
    )

    assert response.status_code == 409
    assert response.json()["detail"] == (
        "A verified Yahoo league profile is required before roster retrieval"
    )


def test_yahoo_roster_api_requires_authenticated_tenant_connection(
    client, database_session, monkeypatch
):
    from app import main

    seed_yahoo_profile(database_session)
    monkeypatch.setattr(main, "load_oauth_tokens", lambda session, **kwargs: None)
    response = client.get(
        "/v1/leagues/yahoo/131831/roster?season=2026&game_key=470&week=17",
        headers={"Authorization": f"Bearer {make_token('alice')}"},
    )
    assert response.status_code == 409
    assert response.json()["detail"] == "Yahoo account is not connected"


def test_yahoo_roster_api_does_not_disclose_another_tenants_league(
    client, database_session, monkeypatch
):
    from app import main

    seed_yahoo_profile(database_session, owner="bob")
    monkeypatch.setattr(
        main,
        "load_oauth_tokens",
        lambda session, **kwargs: pytest.fail("cross-tenant token lookup must not occur"),
    )
    response = client.get(
        "/v1/leagues/yahoo/131831/roster?season=2026&game_key=470&week=17",
        headers={"Authorization": f"Bearer {make_token('alice')}"},
    )
    assert response.status_code == 404


def test_yahoo_roster_api_requires_authentication(client):
    response = client.get("/v1/leagues/yahoo/131831/roster?season=2026&game_key=470")
    assert response.status_code == 401


def test_yahoo_roster_api_rejects_game_key_not_bound_to_verified_profile(
    client, database_session, monkeypatch
):
    from app import main

    seed_yahoo_profile(database_session)
    monkeypatch.setattr(
        main,
        "load_oauth_tokens",
        lambda session, **kwargs: pytest.fail("mismatched game key must fail before token access"),
    )
    response = client.get(
        "/v1/leagues/yahoo/131831/roster?season=2026&game_key=423",
        headers={"Authorization": f"Bearer {make_token('alice')}"},
    )
    assert response.status_code == 409
    assert response.json()["detail"] == (
        "Yahoo game, league, or team identity does not match the verified league profile"
    )


def test_yahoo_roster_api_rejects_stale_league_profile_before_provider_call(
    client, database_session, monkeypatch
):
    from app import main

    seed_yahoo_profile(database_session)
    profile = database_session.query(LeagueProfileRow).one()
    profile.retrieved_at = datetime.now(UTC) - timedelta(days=8)
    database_session.commit()
    monkeypatch.setattr(
        main,
        "load_oauth_tokens",
        lambda session, **kwargs: pytest.fail("stale profile must fail before token access"),
    )
    response = client.get(
        "/v1/leagues/yahoo/131831/roster?season=2026&game_key=470&week=17",
        headers={"Authorization": f"Bearer {make_token('alice')}"},
    )
    assert response.status_code == 409
    assert response.json()["detail"] == (
        "Yahoo league profile is stale or future-dated; refresh league settings before roster retrieval"
    )


def test_yahoo_roster_api_handles_unavailable_token_vault_safely(
    client, database_session, monkeypatch
):
    from app import main
    from app.services.oauth_token_vault import TokenVaultUnavailable

    seed_yahoo_profile(database_session)
    monkeypatch.setattr(
        main,
        "load_oauth_tokens",
        lambda session, **kwargs: (_ for _ in ()).throw(TokenVaultUnavailable("vault unavailable")),
    )
    response = client.get(
        "/v1/leagues/yahoo/131831/roster?season=2026&game_key=470&week=17",
        headers={"Authorization": f"Bearer {make_token('alice')}"},
    )
    assert response.status_code == 503
    assert response.json()["detail"] == (
        "Yahoo credentials could not be safely loaded; reconnect the account"
    )


def test_yahoo_roster_api_rejects_token_without_expiry_before_provider_call(
    client, database_session, monkeypatch
):
    from app import main

    seed_yahoo_profile(database_session)
    monkeypatch.setattr(
        main,
        "load_oauth_tokens",
        lambda session, **kwargs: {"access_token": "token-without-expiry"},
    )
    monkeypatch.setattr(
        main,
        "fetch_yahoo_team_roster",
        lambda *args, **kwargs: pytest.fail("token without expiry must fail before provider call"),
    )
    response = client.get(
        "/v1/leagues/yahoo/131831/roster?season=2026&game_key=470&week=17",
        headers={"Authorization": f"Bearer {make_token('alice')}"},
    )
    assert response.status_code == 409
    assert response.json()["detail"] == (
        "Yahoo access-token expiry is missing; reconnect the account"
    )


def test_yahoo_roster_api_rejects_expired_token_returned_by_refresh(
    client, database_session, monkeypatch
):
    from app import main

    seed_yahoo_profile(database_session)
    monkeypatch.setattr(
        main,
        "load_oauth_tokens",
        lambda session, **kwargs: {
            "access_token": "expired-access",
            "refresh_token": "refresh-token",
            "expires_at": datetime.now(UTC) - timedelta(minutes=1),
        },
    )
    monkeypatch.setattr(
        main,
        "refresh_yahoo_access_token",
        lambda *args, **kwargs: {
            "access_token": "still-expired",
            "expires_at": datetime.now(UTC) - timedelta(minutes=1),
        },
    )
    monkeypatch.setattr(
        main,
        "fetch_yahoo_team_roster",
        lambda *args, **kwargs: pytest.fail("expired refreshed token must not reach Yahoo API"),
    )
    response = client.get(
        "/v1/leagues/yahoo/131831/roster?season=2026&game_key=470&week=17",
        headers={"Authorization": f"Bearer {make_token('alice')}"},
    )
    assert response.status_code == 409
    assert response.json()["detail"] == (
        "Yahoo access token expired or could not be refreshed; reconnect the account"
    )


def _team_roster_payload(team_id: str) -> dict:
    provider_player_id = "yahoo-123" if team_id == "8" else "yahoo-456"
    player_name = "Yahoo Player" if team_id == "8" else "Opponent Player"
    return {
        "team": {
            "team_key": f"470.l.131831.t.{team_id}",
            "roster": {
                "players": {
                    "player": [
                        {
                            "player_id": provider_player_id,
                            "name": {"full": player_name},
                            "display_position": "WR",
                            "eligible_positions": [{"position": "WR"}],
                        }
                    ]
                }
            },
        }
    }


def test_authenticated_team_roster_sync_persists_every_team_as_verified_snapshots(
    client, database_session, monkeypatch
):
    from app import main
    from app.db.models import YahooTeamRosterPlayerRow, YahooTeamRosterSnapshotRow

    seed_yahoo_profile(database_session)
    monkeypatch.setattr(
        main,
        "load_oauth_tokens",
        lambda session, **kwargs: {
            "access_token": "tenant-private-token",
            "expires_at": datetime.now(UTC) + timedelta(hours=1),
        },
    )
    calls = []
    monkeypatch.setattr(
        main,
        "fetch_yahoo_league_teams",
        lambda token, league_key: {
            "teams": {
                "team": [
                    {"team_key": "470.l.131831.t.8", "name": "Own Team"},
                    {"team_key": "470.l.131831.t.9", "name": "Opponent"},
                ]
            }
        },
    )

    def fake_roster(token, league_key, team_id, *, week=1):
        calls.append((token, league_key, team_id))
        return _team_roster_payload(team_id)

    monkeypatch.setattr(main, "fetch_yahoo_team_roster", fake_roster)
    response = client.post(
        "/v1/leagues/yahoo/131831/team-rosters/sync?season=2026&game_key=470&week=17",
        headers={"Authorization": f"Bearer {make_token('alice')}"},
    )

    assert response.status_code == 200, response.text
    assert calls == [
        ("tenant-private-token", "470.l.131831", "8"),
        ("tenant-private-token", "470.l.131831", "9"),
    ]
    body = response.json()
    assert body["team_count"] == 2
    assert body["snapshot_state"] == "authenticated_verified"
    assert body["lineup_state"] == "not_verified"
    snapshots = database_session.query(YahooTeamRosterSnapshotRow).all()
    assert {row.provider_team_id for row in snapshots} == {"8", "9"}
    assert all(row.completeness_state == "authenticated_verified" for row in snapshots)
    player_rows = database_session.query(YahooTeamRosterPlayerRow).all()
    assert len(player_rows) == 2
    assert {row.canonical_player_id for row in player_rows} == {"nfl:player:1", "nfl:player:2"}


def test_authenticated_team_roster_sync_rolls_back_all_snapshots_on_team_identity_mismatch(
    client, database_session, monkeypatch
):
    from app import main
    from app.db.models import YahooTeamRosterSnapshotRow

    seed_yahoo_profile(database_session)
    monkeypatch.setattr(
        main,
        "load_oauth_tokens",
        lambda session, **kwargs: {
            "access_token": "tenant-private-token",
            "expires_at": datetime.now(UTC) + timedelta(hours=1),
        },
    )
    monkeypatch.setattr(
        main,
        "fetch_yahoo_league_teams",
        lambda token, league_key: {
            "teams": {
                "team": [
                    {"team_key": "470.l.131831.t.8"},
                    {"team_key": "470.l.131831.t.9"},
                ]
            }
        },
    )
    monkeypatch.setattr(
        main,
        "fetch_yahoo_team_roster",
        lambda token, league_key, team_id, *, week=1: (
            _team_roster_payload("8" if team_id == "8" else "99")
        ),
    )
    response = client.post(
        "/v1/leagues/yahoo/131831/team-rosters/sync?season=2026&game_key=470&week=17",
        headers={"Authorization": f"Bearer {make_token('alice')}"},
    )

    assert response.status_code == 422
    assert database_session.query(YahooTeamRosterSnapshotRow).count() == 0


def test_authenticated_team_roster_sync_requires_authentication(client):
    response = client.post(
        "/v1/leagues/yahoo/131831/team-rosters/sync?season=2026&game_key=470&week=17"
    )
    assert response.status_code == 401


def test_authenticated_team_roster_sync_rejects_missing_verified_team_count(
    client, database_session, monkeypatch
):
    from app import main
    from app.db.models import LeagueProfileRow

    seed_yahoo_profile(database_session)
    profile = database_session.query(LeagueProfileRow).one()
    updated_configuration = dict(profile.configuration)
    updated_configuration.pop("num_teams")
    profile.configuration = updated_configuration
    database_session.commit()
    monkeypatch.setattr(
        main,
        "load_oauth_tokens",
        lambda *args, **kwargs: pytest.fail("missing verified team count must fail before token access"),
    )
    response = client.post(
        "/v1/leagues/yahoo/131831/team-rosters/sync?season=2026&game_key=470&week=17",
        headers={"Authorization": f"Bearer {make_token('alice')}"},
    )
    assert response.status_code == 409
    assert database_session.query(LeagueProfileRow).one().configuration.get("num_teams") is None

def test_authenticated_team_roster_sync_rejects_stale_profile_before_token_access(
    client, database_session, monkeypatch
):
    from app import main
    from app.db.models import LeagueProfileRow

    seed_yahoo_profile(database_session)
    profile = database_session.query(LeagueProfileRow).one()
    profile.retrieved_at = datetime.now(UTC) - timedelta(days=365)
    database_session.commit()
    monkeypatch.setattr(
        main,
        "load_oauth_tokens",
        lambda *args, **kwargs: pytest.fail("stale profile must fail before token access"),
    )
    response = client.post(
        "/v1/leagues/yahoo/131831/team-rosters/sync?season=2026&game_key=470&week=17",
        headers={"Authorization": f"Bearer {make_token('alice')}"},
    )
    assert response.status_code == 409
    assert "profile is stale" in response.json()["detail"]


def test_authenticated_team_roster_sync_refreshes_expired_token_before_provider_calls(
    client, database_session, monkeypatch
):
    from app import main
    from app.db.models import YahooTeamRosterSnapshotRow

    seed_yahoo_profile(database_session)
    monkeypatch.setattr(
        main,
        "load_oauth_tokens",
        lambda session, **kwargs: {
            "access_token": "expired-access",
            "refresh_token": "refresh-token",
            "expires_at": datetime.now(UTC) - timedelta(minutes=1),
        },
    )
    refresh_calls = []

    def fake_refresh(session, **kwargs):
        refresh_calls.append(kwargs)
        return {
            "access_token": "fresh-access",
            "refresh_token": "rotated-refresh-token",
            "expires_at": datetime.now(UTC) + timedelta(hours=1),
        }

    monkeypatch.setattr(main, "refresh_yahoo_access_token", fake_refresh)
    provider_tokens = []
    monkeypatch.setattr(
        main,
        "fetch_yahoo_league_teams",
        lambda token, league_key: {
            "teams": {
                "team": [
                    {"team_key": "470.l.131831.t.8"},
                    {"team_key": "470.l.131831.t.9"},
                ]
            }
        },
    )

    def fake_roster(token, league_key, team_id, *, week=1):
        provider_tokens.append(token)
        return _team_roster_payload(team_id)

    monkeypatch.setattr(main, "fetch_yahoo_team_roster", fake_roster)
    response = client.post(
        "/v1/leagues/yahoo/131831/team-rosters/sync?season=2026&game_key=470&week=17",
        headers={"Authorization": f"Bearer {make_token('alice')}"},
    )
    assert response.status_code == 200, response.text
    assert len(refresh_calls) == 1
    assert refresh_calls[0]["owner_id"] == "alice"
    assert refresh_calls[0]["provider_user_id"] == "yahoo-user-1"
    assert provider_tokens == ["fresh-access", "fresh-access"]
    assert database_session.query(YahooTeamRosterSnapshotRow).count() == 2


def test_authenticated_team_roster_sync_does_not_expose_another_tenants_profile(
    client, database_session, monkeypatch
):
    from app import main
    from app.db.models import YahooTeamRosterSnapshotRow

    seed_yahoo_profile(database_session, owner="alice")
    monkeypatch.setattr(
        main,
        "load_oauth_tokens",
        lambda *args, **kwargs: pytest.fail("foreign tenant must not reach token access"),
    )
    response = client.post(
        "/v1/leagues/yahoo/131831/team-rosters/sync?season=2026&game_key=470&week=17",
        headers={"Authorization": f"Bearer {make_token('bob')}"},
    )
    assert response.status_code == 404
    assert database_session.query(YahooTeamRosterSnapshotRow).count() == 0



def test_authenticated_team_roster_sync_provider_outage_returns_safe_error_and_writes_no_snapshots(
    client, database_session, monkeypatch
):
    from app import main
    from app.db.models import YahooTeamRosterSnapshotRow
    from app.services.yahoo_api import YahooAPIError

    seed_yahoo_profile(database_session)
    monkeypatch.setattr(
        main,
        "load_oauth_tokens",
        lambda session, **kwargs: {
            "access_token": "tenant-private-token",
            "expires_at": datetime.now(UTC) + timedelta(hours=1),
        },
    )
    monkeypatch.setattr(
        main,
        "fetch_yahoo_league_teams",
        lambda token, league_key: {
            "teams": {
                "team": [
                    {"team_key": "470.l.131831.t.8"},
                    {"team_key": "470.l.131831.t.9"},
                ]
            }
        },
    )
    calls = []

    def fetch_roster(token, league_key, team_id, *, week=1):
        calls.append(team_id)
        if team_id == "9":
            raise YahooAPIError("simulated provider outage with private details")
        return _team_roster_payload(team_id)

    monkeypatch.setattr(main, "fetch_yahoo_team_roster", fetch_roster)
    response = client.post(
        "/v1/leagues/yahoo/131831/team-rosters/sync?season=2026&game_key=470&week=17",
        headers={"Authorization": f"Bearer {make_token('alice')}"},
    )

    assert response.status_code == 502
    assert response.json()["detail"] == (
        "Yahoo league team-roster retrieval failed; no partial snapshot set was committed"
    )
    assert calls == ["8", "9"]
    assert database_session.query(YahooTeamRosterSnapshotRow).count() == 0
