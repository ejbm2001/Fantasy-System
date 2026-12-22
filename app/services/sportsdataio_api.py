"""SportsDataIO HTTP client; API credentials are supplied at runtime only."""
from typing import Any
import httpx


class SportsDataIOError(RuntimeError):
    pass


class SportsDataIOClient:
    BASE_URL = "https://api.sportsdata.io/v3/nfl"

    def __init__(self, api_key: str):
        if not isinstance(api_key, str) or not api_key.strip():
            raise ValueError("SportsDataIO API key is required")
        self._api_key = api_key.strip()

    def _get(self, path: str, params: dict[str, Any] | None = None):
        query = dict(params or {})
        query["key"] = self._api_key
        try:
            response = httpx.get(f"{self.BASE_URL}/{path.lstrip('/')}", params=query, timeout=20)
            response.raise_for_status()
            data = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise SportsDataIOError("SportsDataIO request failed") from exc
        if not isinstance(data, list):
            raise SportsDataIOError("SportsDataIO returned an unexpected payload")
        return data

    def fetch_player_profiles(self):
        return self._get("scores/json/Players")

    def fetch_player_details(self):
        return self._get("scores/json/PlayerDetails")

    def fetch_injuries(self, season, week):
        return self._get(f"scores/json/Injuries/{season}/{week}")

    def fetch_depth_charts(self):
        return self._get("scores/json/DepthCharts")

    def fetch_transactions(self, transaction_date):
        return self._get(f"scores/json/PlayerTransactionsByDate/{transaction_date.isoformat()}")

    def fetch_weekly_projections(self, season, week):
        return self._get(f"projections/json/PlayerGameProjectionStatsByWeek/{season}/{week}")
