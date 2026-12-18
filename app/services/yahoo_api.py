"""Bounded, read-only Yahoo Fantasy API client.

The client deliberately exposes GET-only league reads and never accepts an arbitrary
host or URL, preventing token exfiltration through caller-controlled destinations.
"""

import time
from typing import Any

import httpx

YAHOO_FANTASY_API = "https://fantasysports.yahooapis.com/fantasy/v2"
_RETRYABLE_STATUS = {429, 500, 502, 503, 504}


class YahooAPIError(RuntimeError):
    """Normalized provider failure without leaking tokens or response secrets."""


def _normalize_http_error(exc: httpx.HTTPStatusError) -> YahooAPIError:
    """Classify API entitlement failures separately from rejected/expired tokens."""
    status_code = exc.response.status_code
    response_body = exc.response.text.lower()
    if "additional_authorization_required" in response_body or (
        "not authorized to perform this action" in response_body
    ):
        return YahooAPIError(
            "Yahoo Fantasy Sports API access is not approved for this application. "
            "Complete Yahoo's developer access review; refreshing the token will not fix entitlement."
        )
    if "token_rejected" in response_body:
        return YahooAPIError(
            "Yahoo rejected the access token. Refresh it or reconnect the Yahoo account."
        )
    return YahooAPIError(f"Yahoo request failed with HTTP {status_code}")


def _validate_league_key(league_key: str) -> str:
    parts = league_key.strip().split(".")
    if len(parts) != 3 or parts[1] != "l" or not parts[2].isdigit():
        raise ValueError("Yahoo league key must use the game.l.league_id format")
    if not (parts[0].isdigit() or parts[0] == "nfl"):
        raise ValueError("Yahoo game key is invalid")
    return ".".join(parts)


def fetch_yahoo_league(
    access_token: str,
    league_key: str,
    *,
    timeout_seconds: float = 8.0,
    max_attempts: int = 3,
    transport: httpx.BaseTransport | None = None,
    sleep=time.sleep,
) -> dict[str, Any]:
    """Fetch league metadata/settings using bounded retries and a fixed HTTPS host."""
    if not access_token.strip():
        raise ValueError("Yahoo access token is required")
    if not 0 < timeout_seconds <= 20:
        raise ValueError("Yahoo request timeout must be greater than zero and at most 20s")
    if not 1 <= max_attempts <= 3:
        raise ValueError("Yahoo request attempts must be between 1 and 3")
    safe_key = _validate_league_key(league_key)
    url = f"{YAHOO_FANTASY_API}/league/{safe_key};out=settings"
    headers = {
        "Authorization": f"Bearer {access_token}",
        "Accept": "application/json",
        "User-Agent": "DNA-Fantasy/0.1 read-only",
    }
    last_error: Exception | None = None
    with httpx.Client(
        timeout=timeout_seconds,
        transport=transport,
        follow_redirects=False,
    ) as client:
        for attempt in range(max_attempts):
            try:
                response = client.get(url, headers=headers)
                if response.status_code in _RETRYABLE_STATUS:
                    if attempt + 1 < max_attempts:
                        retry_after = response.headers.get("Retry-After", "")
                        try:
                            delay = min(max(float(retry_after), 0.0), 2.0)
                        except ValueError:
                            delay = min(0.25 * (2**attempt), 1.0)
                        sleep(delay)
                        continue
                response.raise_for_status()
                try:
                    payload = response.json()
                except ValueError as exc:
                    raise YahooAPIError("Yahoo returned a non-JSON response") from exc
                if not isinstance(payload, dict):
                    raise YahooAPIError("Yahoo returned an unexpected response shape")
                return payload
            except (httpx.TimeoutException, httpx.NetworkError) as exc:
                last_error = exc
                if attempt + 1 < max_attempts:
                    sleep(min(0.25 * (2**attempt), 1.0))
                    continue
                break
            except httpx.HTTPStatusError as exc:
                raise _normalize_http_error(exc) from exc
    raise YahooAPIError("Yahoo request failed after bounded retries") from last_error


def fetch_yahoo_team_roster(
    access_token: str,
    league_key: str,
    team_id: str,
    *,
    week: int = 1,
    timeout_seconds: float = 8.0,
    max_attempts: int = 3,
    transport: httpx.BaseTransport | None = None,
    sleep=time.sleep,
) -> dict[str, Any]:
    """Fetch one team's roster through a fixed Yahoo HTTPS endpoint (GET only)."""
    if not access_token.strip():
        raise ValueError("Yahoo access token is required")
    if not 0 < timeout_seconds <= 20:
        raise ValueError("Yahoo request timeout must be greater than zero and at most 20s")
    if not 1 <= max_attempts <= 3:
        raise ValueError("Yahoo request attempts must be between 1 and 3")
    safe_league_key = _validate_league_key(league_key)
    safe_team_id = team_id.strip()
    if not safe_team_id.isdigit():
        raise ValueError("Yahoo team ID must be numeric")
    if isinstance(week, bool) or not isinstance(week, int) or not 1 <= week <= 18:
        raise ValueError("Yahoo NFL roster week must be an integer from 1 through 18")
    team_key = f"{safe_league_key}.t.{safe_team_id}"
    url = f"{YAHOO_FANTASY_API}/team/{team_key}/roster;week={week}/players"
    headers = {
        "Authorization": f"Bearer {access_token}",
        "Accept": "application/json",
        "User-Agent": "DNA-Fantasy/0.1 read-only",
    }
    last_error: Exception | None = None
    with httpx.Client(
        timeout=timeout_seconds,
        transport=transport,
        follow_redirects=False,
    ) as client:
        for attempt in range(max_attempts):
            try:
                response = client.get(url, headers=headers)
                if response.status_code in _RETRYABLE_STATUS:
                    if attempt + 1 < max_attempts:
                        retry_after = response.headers.get("Retry-After", "")
                        try:
                            delay = min(max(float(retry_after), 0.0), 2.0)
                        except ValueError:
                            delay = min(0.25 * (2**attempt), 1.0)
                        sleep(delay)
                        continue
                response.raise_for_status()
                try:
                    payload = response.json()
                except ValueError as exc:
                    raise YahooAPIError("Yahoo returned a non-JSON response") from exc
                if not isinstance(payload, dict):
                    raise YahooAPIError("Yahoo returned an unexpected response shape")
                return payload
            except (httpx.TimeoutException, httpx.NetworkError) as exc:
                last_error = exc
                if attempt + 1 < max_attempts:
                    sleep(min(0.25 * (2**attempt), 1.0))
                    continue
                break
            except httpx.HTTPStatusError as exc:
                raise _normalize_http_error(exc) from exc
    raise YahooAPIError("Yahoo request failed after bounded retries") from last_error


def _validate_game_key(game_key: str) -> str:
    safe_key = game_key.strip().lower()
    if safe_key != "nfl" and not safe_key.isdigit():
        raise ValueError("Yahoo game key must be nfl or a numeric game ID")
    return safe_key


def _fetch_user_collection(
    access_token: str,
    resource_path: str,
    *,
    timeout_seconds: float = 8.0,
    max_attempts: int = 3,
    transport: httpx.BaseTransport | None = None,
    sleep=time.sleep,
) -> dict[str, Any]:
    if not access_token.strip():
        raise ValueError("Yahoo access token is required")
    if not 0 < timeout_seconds <= 20:
        raise ValueError("Yahoo request timeout must be greater than zero and at most 20s")
    if not 1 <= max_attempts <= 3:
        raise ValueError("Yahoo request attempts must be between 1 and 3")
    url = f"{YAHOO_FANTASY_API}/{resource_path}"
    headers = {
        "Authorization": f"Bearer {access_token}",
        "Accept": "application/json",
        "User-Agent": "DNA-Fantasy/0.1 read-only",
    }
    last_error: Exception | None = None
    with httpx.Client(
        timeout=timeout_seconds,
        transport=transport,
        follow_redirects=False,
    ) as client:
        for attempt in range(max_attempts):
            try:
                response = client.get(url, headers=headers)
                if response.status_code in _RETRYABLE_STATUS:
                    if attempt + 1 < max_attempts:
                        retry_after = response.headers.get("Retry-After", "")
                        try:
                            delay = min(max(float(retry_after), 0.0), 2.0)
                        except ValueError:
                            delay = min(0.25 * (2**attempt), 1.0)
                        sleep(delay)
                        continue
                response.raise_for_status()
                try:
                    payload = response.json()
                except ValueError as exc:
                    raise YahooAPIError("Yahoo returned a non-JSON response") from exc
                if not isinstance(payload, dict):
                    raise YahooAPIError("Yahoo returned an unexpected response shape")
                return payload
            except (httpx.TimeoutException, httpx.NetworkError) as exc:
                last_error = exc
                if attempt + 1 < max_attempts:
                    sleep(min(0.25 * (2**attempt), 1.0))
                    continue
                break
            except httpx.HTTPStatusError as exc:
                raise _normalize_http_error(exc) from exc
    raise YahooAPIError("Yahoo request failed after bounded retries") from last_error



def fetch_yahoo_league_teams(
    access_token: str,
    league_key: str,
    *,
    timeout_seconds: float = 8.0,
    max_attempts: int = 3,
    transport: httpx.BaseTransport | None = None,
    sleep=time.sleep,
) -> dict[str, Any]:
    """Fetch the league's team directory through a fixed Yahoo HTTPS endpoint.

    This is a read-only provider primitive. The caller must still bind the response
    to an OAuth-authenticated tenant and a previously verified league profile.
    """
    safe_key = _validate_league_key(league_key)
    return _fetch_user_collection(
        access_token,
        f"league/{safe_key}/teams",
        timeout_seconds=timeout_seconds,
        max_attempts=max_attempts,
        transport=transport,
        sleep=sleep,
    )


def fetch_yahoo_user_leagues(
    access_token: str,
    *,
    game_key: str = "nfl",
    timeout_seconds: float = 8.0,
    max_attempts: int = 3,
    transport: httpx.BaseTransport | None = None,
    sleep=time.sleep,
) -> dict[str, Any]:
    """Fetch leagues belonging to the authenticated Yahoo user for one game."""
    safe_game_key = _validate_game_key(game_key)
    return _fetch_user_collection(
        access_token,
        f"users;use_login=1/games;game_keys={safe_game_key}/leagues",
        timeout_seconds=timeout_seconds,
        max_attempts=max_attempts,
        transport=transport,
        sleep=sleep,
    )


def fetch_yahoo_user_teams(
    access_token: str,
    *,
    game_key: str = "nfl",
    timeout_seconds: float = 8.0,
    max_attempts: int = 3,
    transport: httpx.BaseTransport | None = None,
    sleep=time.sleep,
) -> dict[str, Any]:
    """Fetch teams owned by the authenticated Yahoo user for one game."""
    safe_game_key = _validate_game_key(game_key)
    return _fetch_user_collection(
        access_token,
        f"users;use_login=1/games;game_keys={safe_game_key}/teams",
        timeout_seconds=timeout_seconds,
        max_attempts=max_attempts,
        transport=transport,
        sleep=sleep,
    )


def fetch_yahoo_available_players(
    access_token: str,
    league_key: str,
    *,
    start: int = 0,
    count: int = 25,
    timeout_seconds: float = 8.0,
    max_attempts: int = 3,
    transport: httpx.BaseTransport | None = None,
    sleep=time.sleep,
) -> dict[str, Any]:
    """Fetch one bounded page of Yahoo league free agents; pagination is caller-owned."""
    if not access_token.strip():
        raise ValueError("Yahoo access token is required")
    if not 0 < timeout_seconds <= 20:
        raise ValueError("Yahoo request timeout must be greater than zero and at most 20s")
    if not 1 <= max_attempts <= 3:
        raise ValueError("Yahoo request attempts must be between 1 and 3")
    if not isinstance(start, int) or start < 0:
        raise ValueError("Yahoo available-player start offset must be nonnegative")
    if not isinstance(count, int) or not 1 <= count <= 25:
        raise ValueError("Yahoo available-player page size must be between 1 and 25")
    safe_key = _validate_league_key(league_key)
    return _fetch_user_collection(
        access_token,
        f"league/{safe_key}/players;status=A;start={start};count={count}",
        timeout_seconds=timeout_seconds,
        max_attempts=max_attempts,
        transport=transport,
        sleep=sleep,
    )
