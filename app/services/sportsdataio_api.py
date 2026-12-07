"""Bounded read-only SportsDataIO NFL feed client.

The API key is sent in the documented subscription-key header, never in a URL.
This client fetches provider payloads only; canonical identity mapping, evidence
normalization, source-registry authorization and persistence remain separate gates.
"""

import time
from datetime import date
from typing import Any

import httpx

SPORTSDATAIO_NFL_API = "https://api.sportsdata.io/v3/nfl"
_RETRYABLE_STATUS = {429, 500, 502, 503, 504}


class SportsDataIOError(RuntimeError):
    """Provider error without response bodies, credentials or sensitive diagnostics."""


class SportsDataIOClient:
    def __init__(
        self,
        api_key: str,
        *,
        timeout_seconds: float = 8.0,
        max_attempts: int = 3,
        transport: httpx.BaseTransport | None = None,
        sleep=time.sleep,
    ) -> None:
        if not api_key.strip():
            raise ValueError("SportsDataIO API key is required")
        if not 0 < timeout_seconds <= 20:
            raise ValueError(
                "SportsDataIO timeout must be greater than zero and at most 20s"
            )
        if not 1 <= max_attempts <= 3:
            raise ValueError("SportsDataIO attempts must be between 1 and 3")
        self._api_key = api_key.strip()
        self._timeout_seconds = timeout_seconds
        self._max_attempts = max_attempts
        self._transport = transport
        self._sleep = sleep

    def _get_list(self, path: str) -> list[dict[str, Any]]:
        if not path.startswith(("/scores/json/", "/stats/json/", "/projections/json/")):
            raise ValueError("Unsupported SportsDataIO feed path")
        url = f"{SPORTSDATAIO_NFL_API}{path}"
        headers = {
            "Ocp-Apim-Subscription-Key": self._api_key,
            "Accept": "application/json",
            "User-Agent": "DNA-Fantasy/0.1 read-only",
        }
        last_error: Exception | None = None
        with httpx.Client(
            timeout=self._timeout_seconds,
            transport=self._transport,
            follow_redirects=False,
        ) as client:
            for attempt in range(self._max_attempts):
                try:
                    response = client.get(url, headers=headers)
                    if response.status_code in _RETRYABLE_STATUS:
                        if attempt + 1 < self._max_attempts:
                            retry_after = response.headers.get("Retry-After", "")
                            try:
                                delay = min(max(float(retry_after), 0.0), 2.0)
                            except ValueError:
                                delay = min(0.25 * (2**attempt), 1.0)
                            self._sleep(delay)
                            continue
                    response.raise_for_status()
                    try:
                        payload = response.json()
                    except ValueError as exc:
                        raise SportsDataIOError(
                            "SportsDataIO returned non-JSON data"
                        ) from exc
                    if not isinstance(payload, list) or any(
                        not isinstance(item, dict) for item in payload
                    ):
                        raise SportsDataIOError(
                            "SportsDataIO returned an unexpected feed shape"
                        )
                    return payload
                except (httpx.TimeoutException, httpx.NetworkError) as exc:
                    last_error = exc
                    if attempt + 1 < self._max_attempts:
                        self._sleep(min(0.25 * (2**attempt), 1.0))
                        continue
                    break
                except httpx.HTTPStatusError as exc:
                    raise SportsDataIOError(
                        "SportsDataIO request failed with HTTP "
                        f"{exc.response.status_code}"
                    ) from exc
        raise SportsDataIOError(
            "SportsDataIO request failed after bounded retries"
        ) from last_error

    def fetch_player_profiles(self) -> list[dict[str, Any]]:
        """Fetch the all-player roster/profile feed."""
        return self._get_list("/scores/json/PlayersByAvailable")

    def fetch_player_details(self) -> list[dict[str, Any]]:
        """Fetch player details, including roster and injury fields."""
        return self._get_list("/scores/json/Players")

    def fetch_depth_charts(self) -> list[dict[str, Any]]:
        """Fetch depth charts for all teams, including eligible non-active players."""
        return self._get_list("/scores/json/DepthChartsAll")

    def fetch_injuries(self, season: str, week: int) -> list[dict[str, Any]]:
        safe_season = _validate_season(season)
        _validate_week(safe_season, week)
        return self._get_list(f"/stats/json/Injuries/{safe_season}/{week}")

    def fetch_transactions(self, transaction_date: date) -> list[dict[str, Any]]:
        if not isinstance(transaction_date, date):
            raise ValueError("transaction_date must be a date")
        date_segment = transaction_date.strftime("%Y-%b-%d").upper()
        return self._get_list(f"/scores/json/TransactionsByDate/{date_segment}")

    def fetch_weekly_projections(self, season: str, week: int) -> list[dict[str, Any]]:
        safe_season = _validate_season(season)
        _validate_week(safe_season, week)
        return self._get_list(
            f"/projections/json/PlayerGameProjectionStatsByWeek/{safe_season}/{week}"
        )


def _validate_season(season: str) -> str:
    safe = season.strip().upper()
    if len(safe) not in {4, 7} or not safe[:4].isdigit():
        raise ValueError("season must be YYYY or YYYYREG, YYYYPRE, YYYYPOST")
    if len(safe) == 7 and safe[4:] not in {"REG", "PRE", "POST"}:
        raise ValueError("season type must be REG, PRE or POST")
    return safe


def _validate_week(season: str, week: int) -> None:
    season_type = season[4:] if len(season) == 7 else "REG"
    bounds = {"PRE": (0, 4), "REG": (1, 18), "POST": (1, 4)}
    labels = {"PRE": "preseason", "REG": "regular season", "POST": "postseason"}
    minimum, maximum = bounds[season_type]
    if not minimum <= week <= maximum:
        raise ValueError(
            f"NFL {labels[season_type]} week must be between {minimum} and {maximum}"
        )
