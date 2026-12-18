"""Bridge normalized provider projections into D.N.A.'s guarded evidence path.

This module performs no network access and never enables a source. Callers must
register and explicitly authorize the provider for the projection category.
"""

import json
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.db.models import EvidenceRow
from app.services.integrity_firewall import EvidenceCategory, EvidenceState
from app.services.nfl_ingestion import NFLClaim, ingest_nfl_claim
from app.services.nfl_provider_contract import NormalizedNFLProjection


def ingest_gridiron_projections(
    session: Session,
    projections: list[NormalizedNFLProjection],
    *,
    source_key: str = "gridiron",
    now: datetime | None = None,
) -> list[EvidenceRow]:
    """Persist GridIron projections through the normal source/freshness/identity gates.

    Provider model outputs are stored as inferred evidence, not verified facts.
    Each row retains its scope, scoring format, publication/retrieval timestamps,
    kickoff, and provider model version.
    """
    current = now or datetime.now(UTC)
    if current.tzinfo is None or current.utcoffset() is None:
        raise ValueError("now must include a timezone")
    current = current.astimezone(UTC)

    stored: list[EvidenceRow] = []
    # A provider batch is one logical unit: a bad row must not leave earlier
    # projections committed in the caller's still-open transaction.
    with session.begin_nested():
        for projection in projections:
            payload = {
                "player_id": projection.canonical_player_id,
                "season": projection.season,
                "season_type": projection.season_type,
                "week": projection.week,
                "scoring_format": projection.scoring_format,
                "projected_points": str(projection.projected_points),
                "standard_deviation": None,
                "published_at": projection.published_at.isoformat(),
                "kickoff_at": (
                    projection.kickoff_at.isoformat() if projection.kickoff_at else None
                ),
                "provider_version": projection.provider_version,
            }
            claim = NFLClaim(
                canonical_player_id=projection.canonical_player_id,
                category=EvidenceCategory.PROJECTION,
                value=json.dumps(payload, sort_keys=True, separators=(",", ":")),
                provider_record_id=projection.provider_record_id,
                state=EvidenceState.INFERRED,
                retrieved_at=projection.retrieved_at,
            )
            stored.append(
                ingest_nfl_claim(
                    session,
                    source_key=source_key,
                    claim=claim,
                    now=current,
                )
            )
    return stored
