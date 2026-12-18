import httpx
import pytest

from app.services.yahoo_api import (
    YahooAPIError,
    fetch_yahoo_league,
    fetch_yahoo_team_roster,
)


def test_fetch_yahoo_league_uses_fixed_host_and_bearer_auth():
    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(200, json={"fantasy_content": {"league": []}})

    payload = fetch_yahoo_league(
        "opaque-token",
        "470.l.131831",
        transport=httpx.MockTransport(handler),
    )
    assert "fantasy_content" in payload
    assert requests[0].url.host == "fantasysports.yahooapis.com"
    assert requests[0].method == "GET"
    assert requests[0].headers["Authorization"] == "Bearer opaque-token"
    assert requests[0].url.path.endswith("/league/470.l.131831;out=settings")


@pytest.mark.parametrize("league_key", ["", "470.l.x", "evil.com/path", "470.t.123", "https://x"])
def test_rejects_invalid_league_keys_before_network(league_key):
    with pytest.raises(ValueError, match="Yahoo"):
        fetch_yahoo_league("token", league_key)


def test_retries_rate_limit_then_succeeds():
    calls = []
    delays = []

    def handler(request):
        calls.append(request)
        if len(calls) == 1:
            return httpx.Response(429, headers={"Retry-After": "0"})
        return httpx.Response(200, json={"ok": True})

    result = fetch_yahoo_league(
        "token",
        "470.l.131831",
        transport=httpx.MockTransport(handler),
        sleep=delays.append,
    )
    assert result == {"ok": True}
    assert len(calls) == 2
    assert delays == [0.0]


def test_normalizes_provider_http_errors_without_exposing_body():
    def handler(request):
        return httpx.Response(403, text="private diagnostic data")

    with pytest.raises(YahooAPIError, match="HTTP 403") as error:
        fetch_yahoo_league(
            "token",
            "470.l.131831",
            transport=httpx.MockTransport(handler),
        )
    assert "private diagnostic data" not in str(error.value)


def test_rejects_redirects_and_invalid_request_limits():
    def handler(request):
        return httpx.Response(302, headers={"Location": "https://attacker.example"})

    with pytest.raises(YahooAPIError, match="HTTP 302"):
        fetch_yahoo_league(
            "token",
            "470.l.131831",
            transport=httpx.MockTransport(handler),
        )
    with pytest.raises(ValueError, match="timeout"):
        fetch_yahoo_league("token", "470.l.131831", timeout_seconds=30)


def test_fetch_yahoo_team_roster_uses_fixed_host_and_team_key():
    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(200, json={"fantasy_content": {"team": []}})

    payload = fetch_yahoo_team_roster(
        "opaque-token",
        "470.l.131831",
        "8",
        week=17,
        transport=httpx.MockTransport(handler),
    )

    assert "fantasy_content" in payload
    assert requests[0].url.host == "fantasysports.yahooapis.com"
    assert requests[0].method == "GET"
    assert requests[0].headers["Authorization"] == "Bearer opaque-token"
    assert requests[0].url.path.endswith("/team/470.l.131831.t.8/roster;week=17/players")


@pytest.mark.parametrize("team_id", ["", "8.t.9", "team-8", "../8"])
def test_fetch_yahoo_team_roster_rejects_invalid_team_ids(team_id):
    with pytest.raises(ValueError, match="team ID"):
        fetch_yahoo_team_roster("token", "470.l.131831", team_id)


@pytest.mark.parametrize(
    ("function_name", "expected_path"),
    [
        ("leagues", "/users;use_login=1/games;game_keys=nfl/leagues"),
        ("teams", "/users;use_login=1/games;game_keys=nfl/teams"),
    ],
)
def test_fetch_logged_in_user_collections_use_fixed_yahoo_host(function_name, expected_path):
    from app.services.yahoo_api import fetch_yahoo_user_leagues, fetch_yahoo_user_teams

    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(200, json={"fantasy_content": {}})

    fetcher = {
        "leagues": fetch_yahoo_user_leagues,
        "teams": fetch_yahoo_user_teams,
    }[function_name]
    fetcher("opaque-token", transport=httpx.MockTransport(handler))
    assert requests[0].url.host == "fantasysports.yahooapis.com"
    assert requests[0].method == "GET"
    assert requests[0].headers["Authorization"] == "Bearer opaque-token"
    assert requests[0].url.path.endswith(expected_path)


@pytest.mark.parametrize("game_key", ["", "../nfl", "nfl/teams", "https://evil"])
def test_user_collection_rejects_untrusted_game_key(game_key):
    from app.services.yahoo_api import fetch_yahoo_user_leagues

    with pytest.raises(ValueError, match="game key"):
        fetch_yahoo_user_leagues("token", game_key=game_key)


def test_fetch_yahoo_available_players_uses_league_scoped_read_only_endpoint():
    from app.services.yahoo_api import fetch_yahoo_available_players

    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(200, json={"fantasy_content": {"league": []}})

    payload = fetch_yahoo_available_players(
        "opaque-token",
        "470.l.131831",
        start=25,
        count=10,
        transport=httpx.MockTransport(handler),
    )

    assert "fantasy_content" in payload
    assert requests[0].url.host == "fantasysports.yahooapis.com"
    assert requests[0].method == "GET"
    assert requests[0].headers["Authorization"] == "Bearer opaque-token"
    assert requests[0].url.path.endswith("/league/470.l.131831/players;status=A;start=25;count=10")


@pytest.mark.parametrize(
    ("start", "count"),
    [(-1, 10), (0, 0), (0, 26), (1.5, 10)],
)
def test_fetch_yahoo_available_players_rejects_invalid_pagination(start, count):
    from app.services.yahoo_api import fetch_yahoo_available_players

    with pytest.raises(ValueError, match="available-player"):
        fetch_yahoo_available_players("token", "470.l.131831", start=start, count=count)


def test_fetch_yahoo_available_players_rejects_invalid_league_key():
    from app.services.yahoo_api import fetch_yahoo_available_players

    with pytest.raises(ValueError, match="Yahoo"):
        fetch_yahoo_available_players("token", "evil.com/path")


def test_distinguishes_missing_fantasy_api_entitlement_from_expired_token():
    def entitlement_handler(request):
        return httpx.Response(
            401,
            json={"error": {"description": 'OAuth oauth_problem="additional_authorization_required"'}},
        )

    with pytest.raises(YahooAPIError, match="access is not approved") as entitlement_error:
        fetch_yahoo_league(
            "token",
            "470.l.131831",
            transport=httpx.MockTransport(entitlement_handler),
        )
    assert "refreshing the token will not fix entitlement" in str(entitlement_error.value)

    def token_handler(request):
        return httpx.Response(
            401,
            json={"error": {"description": 'OAuth oauth_problem="token_rejected"'}},
        )

    with pytest.raises(YahooAPIError, match="rejected the access token"):
        fetch_yahoo_league(
            "token",
            "470.l.131831",
            transport=httpx.MockTransport(token_handler),
        )


def test_fetch_yahoo_league_teams_uses_fixed_host_and_exact_league_key():
    from app.services.yahoo_api import fetch_yahoo_league_teams

    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(200, json={"fantasy_content": {"league": []}})

    payload = fetch_yahoo_league_teams(
        "opaque-token",
        "470.l.131831",
        transport=httpx.MockTransport(handler),
    )

    assert "fantasy_content" in payload
    assert requests[0].url.host == "fantasysports.yahooapis.com"
    assert requests[0].method == "GET"
    assert requests[0].headers["Authorization"] == "Bearer opaque-token"
    assert requests[0].url.path.endswith("/league/470.l.131831/teams")


@pytest.mark.parametrize("league_key", ["", "470.l.x", "470.t.123", "https://evil"])
def test_fetch_yahoo_league_teams_rejects_invalid_league_key(league_key):
    from app.services.yahoo_api import fetch_yahoo_league_teams

    with pytest.raises(ValueError, match="Yahoo"):
        fetch_yahoo_league_teams("token", league_key)


@pytest.mark.parametrize("week", [0, 19, -1, True, 1.5])
def test_fetch_yahoo_team_roster_rejects_invalid_week(week):
    with pytest.raises(ValueError, match="roster week"):
        fetch_yahoo_team_roster("token", "470.l.131831", "8", week=week)
