from datetime import UTC, datetime, timedelta

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.core.config import Settings
from app.db.base import Base
from app.db.models import LeagueProfileRow
from app.db.predictions import StartSitDecisionRow
from app.db.repositories import store_league_profile
from app.db.session import get_db_session
from app.main import app
from app.services import auth
from app.services.prediction_ledger import record_outcome, record_prediction

SECRET = "test-only-secret-that-is-at-least-32-characters-long"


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


def seed_profile(session: Session, owner: str, team: str) -> None:
    store_league_profile(
        session,
        owner_id=owner,
        provider="yahoo",
        provider_user_id=f"user-{owner}",
        provider_league_id="131831",
        provider_team_id=team,
        season=2026,
        configuration={"roster": {"QB": 1}, "scoring": {"pass_td": 6}},
        verification_state="imported_unverified",
        retrieved_at=datetime(2026, 12, 1, 12, tzinfo=UTC),
    )
    session.commit()


def test_league_endpoint_uses_authenticated_tenant_not_query_owner(client, database_session):
    seed_profile(database_session, "alice", "8")
    seed_profile(database_session, "bob", "2")
    response = client.get(
        "/v1/leagues/yahoo/131831?season=2026&owner_id=bob",
        headers={"Authorization": f"Bearer {make_token('alice')}"},
    )
    assert response.status_code == 200
    assert response.json()["provider_team_id"] == "8"


def test_league_endpoint_does_not_disclose_another_tenant(client, database_session):
    seed_profile(database_session, "bob", "2")
    response = client.get(
        "/v1/leagues/yahoo/131831?season=2026",
        headers={"Authorization": f"Bearer {make_token('alice')}"},
    )
    assert response.status_code == 404


def test_league_endpoint_requires_authentication(client, database_session):
    seed_profile(database_session, "alice", "8")
    response = client.get("/v1/leagues/yahoo/131831?season=2026")
    assert response.status_code == 401


def test_league_endpoint_validates_season(client):
    response = client.get(
        "/v1/leagues/yahoo/131831?season=1800",
        headers={"Authorization": f"Bearer {make_token('alice')}"},
    )
    assert response.status_code == 422


def seed_prediction(session, owner: str, key: str, actual: float) -> None:
    prediction = record_prediction(
        session,
        owner_id=owner,
        prediction_key=key,
        league_id="league-accuracy",
        season=2026,
        week=14,
        subject_type="player",
        subject_id="player-123",
        position="RB",
        prediction_type="projection",
        scoring_format="ppr",
        predicted_value=15.0,
        confidence=0.75,
        model_version="dna-test-1",
        evidence_snapshot={"usage": "verified"},
        issued_at=datetime(2026, 12, 1, 12, tzinfo=UTC),
        lock_at=datetime(2026, 12, 6, 13, tzinfo=UTC),
        kickoff_at=datetime(2026, 12, 6, 13, 5, tzinfo=UTC),
    )
    retrieved = datetime(2026, 12, 10, 12, tzinfo=UTC)
    record_outcome(
        session,
        prediction_id=prediction.id,
        actual_value=actual,
        actual_source="test-feed",
        source_record_id=f"test:{key}",
        retrieved_at=retrieved,
        scored_at=retrieved,
    )
    session.commit()


def test_accuracy_endpoint_is_authenticated_and_tenant_scoped(client, database_session):
    seed_prediction(database_session, "alice", "alice-projection", 20.0)
    seed_prediction(database_session, "bob", "bob-projection", 100.0)
    response = client.get(
        "/v1/accuracy/projections?season=2026&week=14&league_id=league-accuracy",
        headers={"Authorization": f"Bearer {make_token('alice')}"},
    )
    assert response.status_code == 200
    assert response.json()["owner_id"] == "alice"
    assert response.json()["count"] == 1
    assert response.json()["mae"] == 5.0


def test_accuracy_endpoint_requires_authentication(client):
    response = client.get("/v1/accuracy/projections?season=2026")
    assert response.status_code == 401



def test_start_sit_capture_uses_authenticated_tenant_and_requires_pre_kickoff_context(
    client, database_session
):
    payload = {
        "decision_key": "league-131831-week14-flex-v1",
        "provider": "yahoo",
        "league_id": "131831",
        "league_configuration_hash": "b" * 64,
        "season": 2026,
        "week": 14,
        "season_type": "REG",
        "lineup_slot": "FLEX",
        "scoring_format": "ppr",
        "recommended_player_id": "canonical-player-a",
        "alternative_player_id": "canonical-player-b",
        "recommended_position": "RB",
        "alternative_position": "WR",
        "recommended_eligibility_verified": True,
        "alternative_eligibility_verified": True,
        "recommended_projected_points": 18.5,
        "alternative_projected_points": 15.0,
        "confidence": 0.82,
        "model_version": "dna-start-sit-test",
        "roster_snapshot": {"eligible": ["canonical-player-a", "canonical-player-b"]},
        "evidence_snapshot": {"injury": "verified", "usage": "verified"},
        "issued_at": "2026-12-01T12:00:00Z",
        "lock_at": "2026-12-06T13:00:00Z",
        "recommended_kickoff_at": "2026-12-06T13:05:00Z",
        "alternative_kickoff_at": "2026-12-06T16:25:00Z",
    }
    headers = {"Authorization": f"Bearer {make_token('alice')}"}
    blocked = client.post("/v1/decisions/start-sit", json=payload, headers=headers)
    assert blocked.status_code == 409

    database_session.add(
        LeagueProfileRow(
            owner_id="alice",
            provider="yahoo",
            provider_user_id="yahoo-user-alice",
            provider_league_id="131831",
            provider_team_id="8",
            season=2026,
            configuration={"roster": {"FLEX": 1}, "scoring": {"format": "ppr"}},
            configuration_hash="b" * 64,
            verification_state="verified",
            retrieved_at=datetime(2026, 12, 1, 12, tzinfo=UTC),
        )
    )
    database_session.flush()
    response = client.post("/v1/decisions/start-sit", json=payload, headers=headers)
    assert response.status_code == 200
    assert response.json()["status"] == "captured_pre_kickoff"
    assert len(response.json()["decision_digest"]) == 64
    stored = database_session.query(StartSitDecisionRow).one()
    assert stored.owner_id == "alice"
    assert stored.league_id == "131831"


def test_start_sit_capture_requires_authentication(client):
    response = client.post("/v1/decisions/start-sit", json={})
    assert response.status_code == 401


def test_start_sit_accuracy_endpoint_requires_authentication(client):
    response = client.get("/v1/accuracy/start-sit?season=2026")
    assert response.status_code == 401
