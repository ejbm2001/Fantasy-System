from datetime import UTC, datetime, timedelta

import jwt
import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import app
from app.services import auth

client = TestClient(app)
SECRET = "test-only-secret-that-is-at-least-32-characters-long"


@pytest.fixture(autouse=True)
def configured_auth(monkeypatch):
    monkeypatch.setattr(
        auth,
        "get_settings",
        lambda: Settings(
            jwt_secret=SECRET,
            jwt_issuer="dna-auth",
            jwt_audience="dna-api",
        ),
    )


def make_token(**overrides):
    now = datetime.now(UTC)
    claims = {
        "sub": "trusted-user-123",
        "iss": "dna-auth",
        "aud": "dna-api",
        "iat": now,
        "exp": now + timedelta(minutes=5),
    }
    claims.update(overrides)
    return jwt.encode(claims, SECRET, algorithm="HS256")


def test_identity_comes_from_verified_subject_claim():
    response = client.get("/v1/me", headers={"Authorization": f"Bearer {make_token()}"})
    assert response.status_code == 200
    assert response.json() == {"user_id": "trusted-user-123"}


def test_request_cannot_override_identity_with_query_parameter():
    response = client.get(
        "/v1/me?owner_id=attacker",
        headers={"Authorization": f"Bearer {make_token()}"},
    )
    assert response.status_code == 200
    assert response.json()["user_id"] == "trusted-user-123"


@pytest.mark.parametrize(
    "claims",
    [
        {"exp": datetime.now(UTC) - timedelta(minutes=1)},
        {"iss": "untrusted-issuer"},
        {"aud": "another-api"},
        {"sub": ""},
    ],
)
def test_invalid_claims_are_rejected(claims):
    response = client.get("/v1/me", headers={"Authorization": f"Bearer {make_token(**claims)}"})
    assert response.status_code == 401


def test_bad_signature_is_rejected():
    token = jwt.encode(
        {
            "sub": "trusted-user-123",
            "iss": "dna-auth",
            "aud": "dna-api",
            "exp": datetime.now(UTC) + timedelta(minutes=5),
        },
        "different-secret-with-at-least-32-characters",
        algorithm="HS256",
    )
    response = client.get("/v1/me", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 401


def test_missing_bearer_token_is_rejected():
    response = client.get("/v1/me")
    assert response.status_code == 401


def test_auth_fails_closed_without_configured_secret(monkeypatch):
    monkeypatch.setattr(auth, "get_settings", lambda: Settings(jwt_secret=None))
    response = client.get("/v1/me", headers={"Authorization": f"Bearer {make_token()}"})
    assert response.status_code == 503


def test_whitespace_only_subject_is_rejected():
    response = client.get(
        "/v1/me",
        headers={"Authorization": f"Bearer {make_token(sub='   ')}"},
    )
    assert response.status_code == 401


def test_token_signed_with_unapproved_algorithm_is_rejected():
    token = jwt.encode(
        {
            "sub": "trusted-user-123",
            "iss": "dna-auth",
            "aud": "dna-api",
            "exp": datetime.now(UTC) + timedelta(minutes=5),
        },
        SECRET,
        algorithm="HS384",
    )
    response = client.get("/v1/me", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 401


def test_token_not_yet_valid_is_rejected():
    token = make_token(nbf=datetime.now(UTC) + timedelta(minutes=5))
    response = client.get("/v1/me", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 401


def test_short_authentication_secret_fails_closed(monkeypatch):
    monkeypatch.setattr(auth, "get_settings", lambda: Settings(jwt_secret="too-short"))
    response = client.get(
        "/v1/me",
        headers={"Authorization": f"Bearer {make_token()}"},
    )
    assert response.status_code == 503
