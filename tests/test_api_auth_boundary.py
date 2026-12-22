from fastapi.testclient import TestClient

def test_protected_api_routes_require_bearer_authentication():
    from app.main import app
    client=TestClient(app)
    assert client.get("/health").status_code==200
    assert client.get("/v1/me").status_code==401
    assert client.get("/v1/predictions?season=2026").status_code==401
