"""Authenticated Yahoo Fantasy API transport for team-level schedules.

OAuth access tokens are supplied at runtime by the caller and are never stored.
"""
from __future__ import annotations

from collections.abc import Callable, Iterable
from urllib.request import Request, urlopen

from .yahoo_schedule import YahooScheduleResult, parse_yahoo_team_matchups


class YahooApiError(RuntimeError):
    """Raised when Yahoo schedule retrieval fails."""


Transport = Callable[[str, str, float], str]


def _https_get_xml(url: str, access_token: str, timeout: float) -> str:
    request = Request(
        url,
        headers={
            "Authorization": f"Bearer {access_token}",
            "Accept": "application/xml",
            "User-Agent": "DNA-Fantasy-Intelligence/0.1",
        },
    )
    with urlopen(request, timeout=timeout) as response:
        if response.status != 200:
            raise YahooApiError(f"Yahoo returned HTTP {response.status}")
        return response.read().decode("utf-8")


class YahooFantasyScheduleClient:
    """Fetch one authenticated team-level schedule per expected team.

    OAuth token lifecycle is intentionally external: pass a current access
    token from a secure runtime secret store. No refresh token is persisted.
    """

    base_url = "https://fantasysports.yahooapis.com/fantasy/v2"

    def __init__(
        self,
        access_token: str,
        *,
        transport: Transport = _https_get_xml,
        timeout_seconds: float = 20.0,
    ):
        if not access_token or not access_token.strip():
            raise ValueError("Yahoo access token is required")
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        self._access_token = access_token
        self.transport = transport
        self.timeout_seconds = timeout_seconds

    def fetch_team_matchups(
        self,
        league_key: str,
        team_keys: Iterable[str],
        weeks: Iterable[int],
    ) -> YahooScheduleResult:
        keys = tuple(dict.fromkeys(str(key) for key in team_keys))
        week_values = tuple(sorted({int(week) for week in weeks}))
        if not league_key or not keys or not week_values:
            raise ValueError("league_key, team_keys, and weeks are required")
        if any(not key.startswith(f"{league_key}.t.") for key in keys):
            raise ValueError("every team key must belong to the requested Yahoo league")
        if any(week < 1 or week > 30 for week in week_values):
            raise ValueError("week is outside supported range")

        week_selector = ",".join(str(week) for week in week_values)
        documents = {}
        for team_key in keys:
            url = f"{self.base_url}/team/{team_key}/matchups;weeks={week_selector}"
            try:
                documents[team_key] = self.transport(
                    url, self._access_token, self.timeout_seconds
                )
            except Exception as exc:
                raise YahooApiError(f"Yahoo schedule request failed for {team_key}") from exc

        result = parse_yahoo_team_matchups(documents, keys, week_values)
        if not result.complete:
            raise YahooApiError(
                "Yahoo schedule coverage incomplete: "
                f"missing={result.missing_team_responses}, "
                f"unmatched={result.unmatched_team_keys}, conflicts={result.conflicts}"
            )
        return result
