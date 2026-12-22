"""Explicit, disabled-by-default SportsDataIO source registration."""
from sqlalchemy.orm import Session
from app.db.models import SourceRegistryRow
from app.services.integrity_firewall import EvidenceCategory
from app.services.sportsdataio_ingestion import SOURCE_KEY


_REQUIRED = sorted({
    EvidenceCategory.PLAYER_IDENTITY.value,
    EvidenceCategory.TEAM_ASSIGNMENT.value,
    EvidenceCategory.INJURY.value,
    EvidenceCategory.GAME_STATUS.value,
    EvidenceCategory.TRANSACTION.value,
    EvidenceCategory.DEPTH_CHART.value,
    EvidenceCategory.PROJECTION.value,
})


def ensure_sportsdataio_source(session: Session) -> SourceRegistryRow:
    """Create the registry row disabled; never silently enable or broaden authority."""
    source = session.query(SourceRegistryRow).filter_by(provider_key=SOURCE_KEY).one_or_none()
    if source is None:
        source = SourceRegistryRow(
            provider_key=SOURCE_KEY,
            display_name="SportsDataIO NFL",
            source_type="commercial_api",
            supported_categories=list(_REQUIRED),
            enabled=False,
            authority_notes="Registered disabled; operator must explicitly enable after entitlement review.",
        )
        session.add(source)
        session.flush()
        return source
    if set(source.supported_categories or []) != set(_REQUIRED):
        raise ValueError("Existing SportsDataIO source registration requires review")
    return source
