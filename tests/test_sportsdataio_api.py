from datetime import date

import httpx
import pytest

from app.services.sportsdataio_api import (
    SPORTSDATAIO_NFL_API,
    SportsDataIOClient,
    SportsDataIOError,
)


def make_client(handler, *, sleep=lambda _: None):
    requests = []
    def wrapped(request):
        requests.append(request)
        return handler(request)
    client = SportsDataIOClient(
        "test-secret-key",
        transport=httpx.MockTransport(wrapped),
        sleep=sleep,
    )
    return client, requests


@pytest.mark.parametrize(
    ("method", "args", "expected_path"),
    [
        ("fetch_player_profiles", (), "/scores/json/PlayersByAvailable"),
        ("fetch_player_details", (), "/scores/json/Players"),
        ("fetch_depth_charts", (), "/scores/json/DepthChartsAll"),
        ("fetch_injuries", ("2026REG", 14), "/stats/json/Injuries/2026REG/14"),
        (
            "fetch_transactions",
            (date(2026, 12, 7),),
            "/scores/json/TransactionsByDate/2026-DEC-07",
        ),
        (
            "fetch_weekly_projections",
            ("2026REG", 14),
            "/projections/json/PlayerGameProjectionStatsByWeek/2026REG/14",
        ),
    ],
)
def test_feed_methods_use_fixed_https_host_and_subscription_header(
    method, args, expected_path
):
    client, requests = make_client(
        lambda request: httpx.Response(200, json=[{"ok": True}])
    )
    result = getattr(client, method)(*args)
    assert result == [{"ok": True}]
    assert requests[0].method == "GET"
    assert requests[0].url.scheme == "https"
    assert requests[0].url.host == "api.sportsdata.io"
    api_path = SPORTSDATAIO_NFL_API.removeprefix("https://api.sportsdata.io")
    assert requests[0].url.path == f"{api_path}{expected_path}"
    assert requests[0].headers["Ocp-Apim-Subscription-Key"] == "test-secret-key"
    assert "test-secret-key" not in str(requests[0].url)


def test_retries_rate_limit_then_succeeds():
    calls = []
    delays = []
    def handler(request):
        calls.append(request)
        if len(calls) == 1:
            return httpx.Response(429, headers={"Retry-After": "0"})
        return httpx.Response(200, json=[{"id": 1}])
    client, _ = make_client(handler, sleep=delays.append)
    assert client.fetch_player_profiles() == [{"id": 1}]
    assert len(calls) == 2
    assert delays == [0.0]


def test_provider_errors_do_not_expose_credentials_or_response_body():
    client, _ = make_client(
        lambda request: httpx.Response(403, text="private provider details")
    )
    with pytest.raises(SportsDataIOError, match="HTTP 403") as error:
        client.fetch_player_profiles()
    assert "private provider details" not in str(error.value)
    assert "test-secret-key" not in str(error.value)


@pytest.mark.parametrize("payload", [{"unexpected": True}, [1, "bad"]])
def test_rejects_unexpected_provider_payload_shapes(payload):
    client, _ = make_client(lambda request: httpx.Response(200, json=payload))
    with pytest.raises(SportsDataIOError, match="unexpected feed shape"):
        client.fetch_player_profiles()


def test_rejects_invalid_credentials_and_request_limits():
    with pytest.raises(ValueError, match="API key"):
        SportsDataIOClient("")
    with pytest.raises(ValueError, match="timeout"):
        SportsDataIOClient("key", timeout_seconds=30)
    with pytest.raises(ValueError, match="attempts"):
        SportsDataIOClient("key", max_attempts=4)


@pytest.mark.parametrize("season", ["", "../2026", "2026BAD", "20260"])
def test_injury_and_projection_methods_reject_invalid_season_before_network(season):
    client = SportsDataIOClient("key")
    with pytest.raises(ValueError, match="season"):
        client.fetch_injuries(season, 1)


@pytest.mark.parametrize("week", [-1, 23])
def test_injury_and_projection_methods_reject_invalid_week(week):
    client = SportsDataIOClient("key")
    with pytest.raises(ValueError, match="week"):
        client.fetch_weekly_projections("2026REG", week)


def test_transaction_feed_requires_date_object():
    client = SportsDataIOClient("key")
    with pytest.raises(ValueError, match="date"):
        client.fetch_transactions("2026-12-07")
