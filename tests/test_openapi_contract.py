from fastapi.testclient import TestClient

from app.main import app


def test_openapi_contract_is_available_and_exposes_core_read_only_and_proof_routes() -> None:
    response = TestClient(app).get("/openapi.json")

    assert response.status_code == 200
    schema = response.json()
    paths = schema["paths"]

    required_operations = {
        ("/health", "get"),
        ("/v1/me", "get"),
        ("/v1/oauth/yahoo/authorize", "get"),
        ("/v1/oauth/yahoo/disconnect", "post"),
        ("/v1/yahoo/leagues/import", "post"),
        ("/v1/leagues/yahoo/{league_id}/roster", "get"),
        ("/v1/predictions/projections", "post"),
        ("/v1/predictions", "get"),
        ("/v1/predictions/{prediction_id}", "get"),
        ("/v1/results/weekly/preview", "get"),
        ("/v1/accuracy/projections", "get"),
        ("/v1/accuracy/rankings", "get"),
        ("/v1/accuracy/start-sit", "get"),
        ("/v1/accuracy/waivers", "get"),
    }

    missing = sorted(
        f"{method.upper()} {path}"
        for path, method in required_operations
        if method not in paths.get(path, {})
    )
    assert not missing, f"OpenAPI contract is missing required operations: {missing}"
