"""GridIron Data normalization into the provider-neutral D.N.A. contract.

Only explicitly crosswalked ESPN IDs are accepted. Unmatched provider records are
returned separately for review and are never fuzzy-matched or ingested.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from hashlib import sha256
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from app.services.nfl_provider_contract import (
    NFLProviderCapabilities,
    NormalizedNFLGame,
    NormalizedNFLProjection,
)


class GridIronNormalizationError(ValueError):
    """A provider payload cannot be safely normalized."""


def normalize_gridiron_projections(
    rows: Sequence[Mapping[str, Any]],
    *,
    season: int,
    season_type: str,
    week: int,
    scoring: str,
    retrieved_at: datetime,
    canonical_player_by_espn_id: Mapping[int, str],
) -> tuple[list[NormalizedNFLProjection], list[dict[str, Any]]]:
    """Normalize GridIron model rows; return unmatched rows without guessing identity."""
    if retrieved_at.tzinfo is None or retrieved_at.utcoffset() is None:
        raise GridIronNormalizationError("retrieved_at must include a timezone")
    retrieved_at = retrieved_at.astimezone(UTC)
    season_type = season_type.strip().upper()
    if season_type != "REG":
        raise GridIronNormalizationError("GridIron weekly projection endpoint supports REG only")
    if scoring not in {"ppr", "half", "standard"}:
        raise GridIronNormalizationError("unsupported GridIron scoring format")
    normalized_scoring = {"ppr": "ppr", "half": "half_ppr", "standard": "non_ppr"}[scoring]
    normalized: list[NormalizedNFLProjection] = []
    unresolved: list[dict[str, Any]] = []
    seen_provider_ids: set[int] = set()

    for row in rows:
        if not isinstance(row, Mapping):
            raise GridIronNormalizationError("projection row must be an object")
        raw_espn_id = row.get("espn_player_id")
        if isinstance(raw_espn_id, bool) or not isinstance(raw_espn_id, int) or raw_espn_id <= 0:
            unresolved.append({"reason": "missing_or_invalid_espn_player_id", "row": dict(row)})
            continue
        if raw_espn_id in seen_provider_ids:
            raise GridIronNormalizationError("duplicate ESPN player ID in projection response")
        seen_provider_ids.add(raw_espn_id)
        canonical_id = canonical_player_by_espn_id.get(raw_espn_id)
        if not canonical_id:
            unresolved.append({"reason": "unmapped_espn_player_id", "row": dict(row)})
            continue

        projection = row.get("gridiron_projection")
        if not isinstance(projection, Mapping):
            unresolved.append({"reason": "gridiron_projection_unavailable", "row": dict(row)})
            continue
        raw_points = projection.get("projected_points")
        if isinstance(raw_points, bool):
            raise GridIronNormalizationError("projected_points must be numeric")
        try:
            points = Decimal(str(raw_points))
        except (InvalidOperation, TypeError, ValueError) as exc:
            raise GridIronNormalizationError("projected_points must be numeric") from exc
        if not points.is_finite() or points < 0:
            raise GridIronNormalizationError("projected_points must be finite and non-negative")

        raw_published = projection.get("as_of")
        raw_kickoff = projection.get("kickoff_utc")
        if not isinstance(raw_published, str) or not raw_published.strip():
            raise GridIronNormalizationError("gridiron_projection.as_of is required")
        if not isinstance(raw_kickoff, str) or not raw_kickoff.strip():
            raise GridIronNormalizationError("gridiron_projection.kickoff_utc is required")
        try:
            published_at = datetime.fromisoformat(raw_published.replace("Z", "+00:00"))
            kickoff_at = datetime.fromisoformat(raw_kickoff.replace("Z", "+00:00"))
        except ValueError as exc:
            raise GridIronNormalizationError("provider timestamps must be ISO-8601") from exc
        if any(value.tzinfo is None or value.utcoffset() is None for value in (published_at, kickoff_at)):
            raise GridIronNormalizationError("provider timestamps must include timezones")

        model_version = projection.get("model_version")
        if model_version is not None and not isinstance(model_version, str):
            raise GridIronNormalizationError("model_version must be a string")
        revision_material = (
            f"{published_at.astimezone(UTC).isoformat()}|{model_version or ''}|{normalized_scoring}"
        )
        revision_id = sha256(revision_material.encode("utf-8")).hexdigest()[:16]
        provider_record_id = (
            f"projection:{season}{season_type}:{week}:espn:{raw_espn_id}:rev:{revision_id}"
        )
        normalized.append(
            NormalizedNFLProjection(
                canonical_player_id=canonical_id,
                provider_record_id=provider_record_id,
                season=season,
                season_type=season_type,
                week=week,
                scoring_format=normalized_scoring,
                projected_points=points,
                published_at=published_at,
                retrieved_at=retrieved_at,
                kickoff_at=kickoff_at,
                provider_version=model_version,
            )
        )
    return normalized, unresolved


class GridIronProjectionAdapter:
    """Read-only projection adapter; schedule/finality are intentionally unsupported."""

    def __init__(
        self,
        client: Any,
        *,
        canonical_player_by_espn_id: Mapping[int, str],
    ) -> None:
        self._client = client
        self._canonical_player_by_espn_id = dict(canonical_player_by_espn_id)
        self.last_unresolved_records: list[dict[str, Any]] = []

    @property
    def capabilities(self) -> NFLProviderCapabilities:
        return NFLProviderCapabilities(
            provider_key="gridiron",
            supports_projections=True,
            supports_schedule=False,
            supports_injuries=False,
            supports_transactions=False,
            supports_results=False,
            supports_final_status=False,
            supports_corrections=False,
        )

    def fetch_projections(
        self,
        *,
        season: int,
        season_type: str,
        week: int,
        scoring_format: str,
    ) -> list[NormalizedNFLProjection]:
        """Fetch and normalize using only the constructor-supplied trusted crosswalk."""
        scoring = {"ppr": "ppr", "half_ppr": "half", "non_ppr": "standard"}.get(scoring_format)
        if scoring is None:
            raise GridIronNormalizationError("unsupported D.N.A. scoring format")
        rows = self._client.fetch_weekly_projections(
            week,
            season=season,
            scoring=scoring,
            source="gridiron",
        )
        normalized, unresolved = normalize_gridiron_projections(
            rows,
            season=season,
            season_type=season_type,
            week=week,
            scoring=scoring,
            retrieved_at=datetime.now(UTC),
            canonical_player_by_espn_id=self._canonical_player_by_espn_id,
        )
        self.last_unresolved_records = unresolved
        return normalized

    def fetch_schedule(self, *, season: int, season_type: str, week: int) -> list[NormalizedNFLGame]:
        """GridIron's projection-only integration does not claim schedule authority."""
        raise NotImplementedError("GridIron schedule/finality adapter is not implemented")
