"""Explicit SportsDataIO source registration; registration never enables a feed."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import SourceRegistryRow
from app.db.repositories import register_source
from app.services.integrity_firewall import EvidenceCategory
from app.services.sportsdataio_ingestion import SOURCE_KEY

_REQUIRED_CATEGORIES = sorted(
    category.value
    for category in (
        EvidenceCategory.PLAYER_IDENTITY,
        EvidenceCategory.TEAM_ASSIGNMENT,
        EvidenceCategory.INJURY,
        EvidenceCategory.GAME_STATUS,
        EvidenceCategory.TRANSACTION,
        EvidenceCategory.DEPTH_CHART,
        EvidenceCategory.PROJECTION,
    )
)


def ensure_sportsdataio_source(session: Session) -> SourceRegistryRow:
    """Create a disabled registry entry, or validate an existing entry without changing it."""
    source = session.scalar(
        select(SourceRegistryRow).where(SourceRegistryRow.provider_key == SOURCE_KEY)
    )
    if source is not None:
        missing = sorted(set(_REQUIRED_CATEGORIES) - set(source.supported_categories))
        if missing:
            raise ValueError("existing SportsDataIO source lacks required categories")
        return source
    return register_source(
        session,
        provider_key=SOURCE_KEY,
        display_name="SportsDataIO NFL",
        source_type="commercial_api",
        supported_categories=_REQUIRED_CATEGORIES,
        authority_notes=(
            "Provider-backed NFL feeds. Enable only after subscription, credential, "
            "data rights and source-authority review are confirmed."
        ),
        enabled=False,
    )
