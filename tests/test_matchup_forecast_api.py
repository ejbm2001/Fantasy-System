from datetime import UTC, datetime, timedelta

import jwt
import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app import main
from app.core.config import Settings
from app.db.base import Base
from app.db.session import get_db_session
from app.services import auth, oauth_token_vault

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
    config = Settings(
        jwt_secret=SECRET,
        jwt_issuer="dna-auth",
        jwt_audience="dna-api",
        oauth_token_encryption_key=Fernet.generate_key().decode("ascii"),
    )
    monkeypatch.setattr(auth, "get_settings", lambda: config)
    monkeypatch.setattr(oauth_token_vault, "get_settings", lambda: config)
    monkeypatch.setattr(main, "settings", config)

    def override_session():
        yield database_session

    main.app.dependency_overrides[get_db_session] = override_session
    yield TestClient(main.app)
    main.app.dependency_overrides.clear()


def make_token(subject="alice"):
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


def valid_payload():
    now = datetime.now(UTC)
    return {
        "season": 2026,
        "week": 16,
        "season_type": "REG",
        "forecast_key": "league-123-week-16",
        "event_definition_version": "matchup-win-v1",
        "event_description": "User team wins the matchup",
        "generation_request": {
            "league_id": "123",
            "league_configuration_hash": "a" * 64,
            "scoring_format": "standard",
            "slot_counts": {"QB": 1},
            "user_lineup": {
                "QB": [{"player_id": "p1", "eligible_slots": ["QB"], "eligibility_verified": True}]
            },
            "opponent_lineup": {
                "QB": [{"player_id": "p2", "eligible_slots": ["QB"], "eligibility_verified": True}]
            },
            "issued_at": (now - timedelta(minutes=1)).isoformat(),
            "lock_at": (now + timedelta(hours=1)).isoformat(),
            "event_cutoff_at": (now + timedelta(hours=3)).isoformat(),
            "environments": [{
                "label": "neutral",
                "probability": 1.0,
                "player_outcomes": {"p1": [10.0, 15.0], "p2": [9.0, 14.0]},
                "source": "model",
                "source_record_id": "claim-1",
                "model_version": "v1",
                "retrieved_at": (now - timedelta(minutes=1)).isoformat(),
                "confidence": 0.8,
            }],
            "samples_per_environment": 10,
            "random_seed": 1,
        },
    }


def test_matchup_forecast_route_requires_authentication(client):
    response = client.post(
        "/v1/dna/leagues/yahoo/123/matchups/forecast",
        json=valid_payload(),
    )
    assert response.status_code == 401


def test_matchup_forecast_route_requires_connected_yahoo_account(client):
    response = client.post(
        "/v1/dna/leagues/yahoo/123/matchups/forecast",
        json=valid_payload(),
        headers={"Authorization": f"Bearer {make_token()}"},
    )
    assert response.status_code == 409
    assert "Yahoo account" in response.json()["detail"]
