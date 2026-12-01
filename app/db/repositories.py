from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import ConflictRow, EvidenceRow, PlayerCrosswalkRow
from app.services.integrity_firewall import EvidenceConflict, EvidenceRecord


def store_evidence(session: Session, record: EvidenceRecord) -> EvidenceRow:
    row = EvidenceRow(
        entity_type=record.entity_type,
        entity_id=record.entity_id,
        category=record.category.value,
        value=record.value,
        provider=record.provider,
        provider_record_id=record.provider_record_id,
        state=record.state.value,
        retrieved_at=record.retrieved_at,
        source_url=record.source_url,
        payload_sha256=record.payload_sha256,
    )
    session.add(row)
    session.flush()
    return row


def store_crosswalk(
    session: Session,
    *,
    provider: str,
    provider_player_id: str,
    canonical_player_id: str,
) -> PlayerCrosswalkRow:
    normalized_provider = provider.strip().lower()
    existing = session.scalar(
        select(PlayerCrosswalkRow).where(
            PlayerCrosswalkRow.provider == normalized_provider,
            PlayerCrosswalkRow.provider_player_id == provider_player_id.strip(),
        )
    )
    if existing:
        if existing.canonical_player_id != canonical_player_id.strip():
            raise ValueError("identity collision: provider ID already maps elsewhere")
        return existing
    row = PlayerCrosswalkRow(
        provider=normalized_provider,
        provider_player_id=provider_player_id.strip(),
        canonical_player_id=canonical_player_id.strip(),
    )
    session.add(row)
    session.flush()
    return row


def store_conflict(session: Session, conflict: EvidenceConflict) -> ConflictRow:
    row = ConflictRow(
        entity_type=conflict.entity_type,
        entity_id=conflict.entity_id,
        category=conflict.category.value,
        values=conflict.values,
        providers=conflict.providers,
        detected_at=conflict.detected_at,
    )
    session.add(row)
    session.flush()
    return row
