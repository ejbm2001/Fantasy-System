from urllib.parse import parse_qs

import httpx
import pytest

from app.services.gridiron_data_api import (
    GridIronDataClient,
    GridIronDataError,
)


def test_fetch_weekly_projections_uses_vendor_model_and_secret_header():
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(
            200,
            json={"projections": [{"player_id": "Example WR#WR", "gridiron_projection": {
                "projected_points": 12.5,
                "as_of": "2026-12-17T18:00:00Z",
                "kickoff_utc": "2026-12-20T18:00:00Z",
                "model_version": "gridiron-v1",
            }}]},
        )

    client = GridIronDataClient("test-secret", transport=httpx.MockTransport(handler))
    rows = client.fetch_weekly_projections(16, season=2026, scoring="half")

    assert len(rows) == 1
    request = calls[0]
    assert request.url.path == "/api/v1/projections/16"
    assert parse_qs(request.url.query.decode()) == {
        "season": ["2026"], "scoring": ["half"], "source": ["gridiron"]
    }
    assert request.headers["x-api-key"] == "test-secret"
    assert "test-secret" not in str(request.url)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"week": 0, "season": 2026},
        {"week": 19, "season": 2026},
        {"week": True, "season": 2026},
        {"week": 16, "season": True},
        {"week": 16, "season": 2026, "scoring": "custom"},
        {"week": 16, "season": 2026, "source": "consensus"},
    ],
)
def test_rejects_invalid_projection_scope(kwargs):
    client = GridIronDataClient("test-secret", transport=httpx.MockTransport(lambda r: None))
    with pytest.raises(ValueError):
        client.fetch_weekly_projections(**kwargs)


def test_rejects_missing_or_malformed_projection_envelope():
    responses = iter([
        httpx.Response(200, json=[]),
        httpx.Response(200, json={"projections": "not-a-list"}),
        httpx.Response(200, json={"projections": [{"player_id": "ok"}, None]}),
    ])

    def handler(request):
        return next(responses)

    client = GridIronDataClient("test-secret", transport=httpx.MockTransport(handler))
    for _ in range(3):
        with pytest.raises(GridIronDataError):
            client.fetch_weekly_projections(16, season=2026)


def test_provider_error_does_not_expose_response_body_or_key():
    def handler(request):
        return httpx.Response(403, text="secret=test-secret plan details")

    client = GridIronDataClient("test-secret", transport=httpx.MockTransport(handler))
    with pytest.raises(GridIronDataError) as exc:
        client.fetch_weekly_projections(16, season=2026)
    assert "403" in str(exc.value)
    assert "test-secret" not in str(exc.value)
    assert "plan details" not in str(exc.value)


def test_retries_rate_limit_once_with_bounded_delay():
    attempts = []
    delays = []

    def handler(request):
        attempts.append(request)
        if len(attempts) == 1:
            return httpx.Response(429, headers={"Retry-After": "30"})
        return httpx.Response(200, json={"projections": []})

    client = GridIronDataClient(
        "test-secret",
        transport=httpx.MockTransport(handler),
        sleep=delays.append,
    )
    assert client.fetch_weekly_projections(16, season=2026) == []
    assert len(attempts) == 2
    assert delays == [1.0]

def test_does_not_follow_redirects_or_send_api_key_to_redirect_target():
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(
            302,
            headers={"Location": "https://untrusted.example/collect?token=test-secret"},
        )

    client = GridIronDataClient("test-secret", transport=httpx.MockTransport(handler))
    with pytest.raises(GridIronDataError) as exc:
        client.fetch_weekly_projections(16, season=2026)

    assert len(calls) == 1
    assert calls[0].url.host == "api.gridirondata.com"
    assert "test-secret" not in str(exc.value)

