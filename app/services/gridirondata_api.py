"""Read-only GridIron Data projection client and strict D.N.A. normalizer.

Only GridIron's separately identified gridiron_projection model output is normalized.
The consensus projected_points field is intentionally excluded from this adapter.
This module does not persist evidence, enable a source, or assert commercial rights.
"""
from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

import httpx

from app.services.nfl_provider_contract import NormalizedNFLProjection

BASE_URL = "https://api.gridirondata.com/api/v1"
SOURCE_KEY = "gridirondata"


class GridIronDataError(RuntimeError):
    """Safe provider error; never includes credentials or raw response bodies."""


class GridIronDataClient:
    def __init__(
        self,
        api_key: str,
        *,
        timeout_seconds: float = 8.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        if not api_key.strip():
            raise ValueError("GridIron Data API key is required")
        if not 0 < timeout_seconds <= 20:
            raise ValueError("timeout_seconds must be greater than zero and at most 20")
        self._api_key = api_key.strip()
        self._timeout_seconds = timeout_seconds
        self._transport = transport

    def fetch_projection_payload(
        self, *, season: int, week: int, scoring_format: str
    ) -> dict[str, Any]:
        if not 2000 <= season <= 2100 or not 1 <= week <= 22:
            raise ValueError("invalid NFL season or week")
        scoring = {"ppr": "ppr", "half_ppr": "half", "non_ppr": "standard"}.get(
            scoring_format
        )
        if scoring is None:
            raise ValueError("GridIron Data does not accept custom scoring formats")
        try:
            with httpx.Client(
                timeout=self._timeout_seconds,
                transport=self._transport,
                follow_redirects=False,
            ) as client:
                response = client.get(
                    f"{BASE_URL}/projections/{week}",
                    params={"season": str(season), "scoring": scoring, "source": "gridiron"},
                    headers={"x-api-key": self._api_key, "Accept": "application/json"},
                )
                response.raise_for_status()
                payload = response.json()
        except httpx.HTTPStatusError as exc:
            raise GridIronDataError(
                f"GridIron Data request failed with HTTP {exc.response.status_code}"
            ) from exc
        except (httpx.TimeoutException, httpx.NetworkError) as exc:
            raise GridIronDataError("GridIron Data request failed") from exc
        except ValueError as exc:
            raise GridIronDataError("GridIron Data returned invalid JSON") from exc
        if not isinstance(payload, dict) or not isinstance(payload.get("projections"), list):
            raise GridIronDataError("GridIron Data returned an unexpected projection shape")
        if payload.get("season") != season or payload.get("week") != week:
            raise GridIronDataError("GridIron Data response season/week does not match request")
        return payload

    @staticmethod
    def normalize_projections(
        payload: dict[str, Any],
        *,
        canonical_player_ids: dict[str, str],
        season: int,
        week: int,
        season_type: str,
        scoring_format: str,
        retrieved_at: datetime,
    ) -> list[NormalizedNFLProjection]:
        """Normalize only explicit provider-ID crosswalk matches; never match by name."""
        if retrieved_at.tzinfo is None or retrieved_at.utcoffset() is None:
            raise ValueError("retrieved_at must include a timezone")
        retrieved = retrieved_at.astimezone(UTC)
        if payload.get("season") != season or payload.get("week") != week:
            raise ValueError("projection payload season/week mismatch")
        normalized: list[NormalizedNFLProjection] = []
        for row in payload["projections"]:
            if not isinstance(row, dict):
                raise ValueError("projection row must be an object")
            provider_id = row.get("player_id")
            if not isinstance(provider_id, str) or not provider_id.strip():
                raise ValueError("projection row is missing player_id")
            canonical_id = canonical_player_ids.get(provider_id)
            if not canonical_id:
                continue
            model = row.get("gridiron_projection")
            if not isinstance(model, dict):
                continue
            points = model.get("projected_points")
            try:
                decimal_points = Decimal(str(points))
            except (InvalidOperation, TypeError, ValueError) as exc:
                raise ValueError("GridIron model projection must be numeric") from exc
            if not decimal_points.is_finite() or decimal_points < 0:
                raise ValueError("GridIron model projection must be finite and non-negative")
            raw_as_of = model.get("as_of")
            if not isinstance(raw_as_of, str) or not raw_as_of.strip():
                raise ValueError("GridIron model projection is missing as_of")
            try:
                published = datetime.fromisoformat(raw_as_of.replace("Z", "+00:00"))
            except ValueError as exc:
                raise ValueError("GridIron model as_of must be an ISO timestamp") from exc
            if published.tzinfo is None or published.utcoffset() is None:
                raise ValueError("GridIron model as_of must include a timezone")
            kickoff = model.get("kickoff_utc")
            kickoff_at = None
            if kickoff is not None:
                if not isinstance(kickoff, str) or not kickoff.strip():
                    raise ValueError("GridIron kickoff_utc must be an ISO timestamp")
                try:
                    kickoff_at = datetime.fromisoformat(kickoff.replace("Z", "+00:00"))
                except ValueError as exc:
                    raise ValueError("GridIron kickoff_utc must be an ISO timestamp") from exc
                if kickoff_at.tzinfo is None or kickoff_at.utcoffset() is None:
                    raise ValueError("GridIron kickoff_utc must include a timezone")
            version = model.get("model_version")
            if not isinstance(version, str) or not version.strip():
                raise ValueError("GridIron model_version is required for provenance")
            record_id = f"projection:{season}{season_type.upper()}:{week}:{provider_id}"
            normalized.append(
                NormalizedNFLProjection(
                    canonical_player_id=canonical_id,
                    provider_record_id=record_id,
                    season=season,
                    season_type=season_type,
                    week=week,
                    scoring_format=scoring_format,
                    projected_points=decimal_points,
                    published_at=published,
                    retrieved_at=retrieved,
                    kickoff_at=kickoff_at,
                    provider_version=version,
                )
            )
        return normalized
