def test_fastapi_application_imports_and_exposes_safety_routes():
    from app.main import app
    paths={route.path for route in app.routes}
    assert "/health" in paths
    assert "/v1/me" in paths
    assert "/v1/predictions" in paths
    assert "/v1/decisions/start-sit" in paths
    assert "/v1/decisions/waiver" in paths
