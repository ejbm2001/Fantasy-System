"""Read-only GridIron Data API client.

This client fetches provider payloads only. It deliberately does not map player
identity, persist evidence, enable a source, or treat consensus projections as
licensed user-facing model output. Those remain separate D.N.A. gates.
"""

from __future__ import annotations

import time
from typing import Any

import httpx

GRIDIRON_DATA_API = "https://api.gridirondata.com/api/v1"
_RETRYABLE_STATUS = {429, 500, 502, 503, 504}
_SCORING = {"ppr", "half", "standard"}


class GridIronDataError(RuntimeError):
    """Provider error without response bodies, credentials, or sensitive diagnostics."""


class GridIronDataClient:
    def __init__(
        self,
        api_key: str,
        *,
        timeout_seconds: float = 8.0,
        max_attempts: int = 2,
        transport: httpx.BaseTransport | None = None,
        sleep=time.sleep,
    ) -> None:
        if not api_key.strip():
            raise ValueError("GridIron Data API key is required")
        if not 0 < timeout_seconds <= 20:
            raise ValueError("timeout_seconds must be greater than zero and at most 20s")
        if not 1 <= max_attempts <= 2:
            raise ValueError("max_attempts must be between 1 and 2")
        self._api_key = api_key.strip()
        self._timeout_seconds = timeout_seconds
        self._max_attempts = max_attempts
        self._transport = transport
        self._sleep = sleep

    def fetch_weekly_projections(
        self,
        week: int,
        *,
        season: int,
        scoring: str = "ppr",
        source: str = "gridiron",
    ) -> list[dict[str, Any]]:
        """Fetch one week; default to GridIron's own model, never consensus.

        source=gridiron is intentional: the vendor documents its consensus
        projected_points field as internal-benchmark only. Commercial display of
        the vendor's own gridiron_projection requires its Pro + Commercial license.
        """
        if isinstance(week, bool) or not isinstance(week, int) or not 1 <= week <= 18:
            raise ValueError("week must be between 1 and 18")
        if isinstance(season, bool) or not isinstance(season, int) or not 2000 <= season <= 2100:
            raise ValueError("season must be a valid NFL season")
        normalized_scoring = scoring.strip().lower()
        if normalized_scoring not in _SCORING:
            raise ValueError("scoring must be ppr, half, or standard")
        if source != "gridiron":
            raise ValueError("only the GridIron model source is permitted")

        headers = {
            "x-api-key": self._api_key,
            "Accept": "application/json",
            "User-Agent": "DNA-Fantasy/0.1 read-only",
        }
        params = {"season": str(season), "scoring": normalized_scoring, "source": "gridiron"}
        url = f"{GRIDIRON_DATA_API}/projections/{week}"
        last_error: Exception | None = None

        with httpx.Client(
            timeout=self._timeout_seconds,
            transport=self._transport,
            follow_redirects=False,
        ) as client:
            for attempt in range(self._max_attempts):
                try:
                    response = client.get(url, headers=headers, params=params)
                    if response.status_code in _RETRYABLE_STATUS:
                        if attempt + 1 < self._max_attempts:
                            retry_after = response.headers.get("Retry-After", "")
                            try:
                                delay = min(max(float(retry_after), 0.0), 1.0)
                            except ValueError:
                                delay = 0.25
                            self._sleep(delay)
                            continue
                    response.raise_for_status()
                    try:
                        payload = response.json()
                    except ValueError as exc:
                        raise GridIronDataError("GridIron Data returned non-JSON data") from exc
                    if not isinstance(payload, dict):
                        raise GridIronDataError("GridIron Data returned an unexpected response shape")
                    rows = payload.get("projections")
                    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
                        raise GridIronDataError("GridIron Data projection list is missing or invalid")
                    return rows
                except (httpx.TimeoutException, httpx.NetworkError) as exc:
                    last_error = exc
                    if attempt + 1 < self._max_attempts:
                        self._sleep(0.25)
                        continue
                    break
                except httpx.HTTPStatusError as exc:
                    raise GridIronDataError(
                        f"GridIron Data request failed with HTTP {exc.response.status_code}"
                    ) from exc

        raise GridIronDataError("GridIron Data request failed after bounded retries") from last_error
