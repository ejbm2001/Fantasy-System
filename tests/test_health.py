from fastapi.testclient import TestClient

from app.main import app
from app.services.data_integrity import INTEGRITY_POLICY_VERSION

client = TestClient(app)


def test_health_endpoint_reports_process_status() -> None:
    response = client.get("/health")
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["integrity_policy_version"] == INTEGRITY_POLICY_VERSION
