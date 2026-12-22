"""Persist normalized NFL claims while preserving conflicting evidence."""
from dataclasses import dataclass
from datetime import datetime
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.db.models import ConflictRow, EvidenceRow
from app.services.integrity_firewall import EvidenceCategory, EvidenceState


@dataclass(frozen=True)
class NFLClaim:
    canonical_player_id: str
    category: EvidenceCategory
    value: str
    provider_record_id: str
    state: EvidenceState
    retrieved_at: datetime
    source_url: str
    payload_sha256: str


def ingest_nfl_claim(session: Session, *, source_key: str, claim: NFLClaim, now: datetime) -> EvidenceRow:
    category = claim.category.value
    existing = session.scalar(select(EvidenceRow).where(
        EvidenceRow.entity_id == claim.canonical_player_id,
        EvidenceRow.category == category,
        EvidenceRow.state == EvidenceState.VERIFIED.value,
    ).order_by(EvidenceRow.retrieved_at.desc()))
    if existing is not None and existing.value != claim.value:
        values = list(dict.fromkeys([existing.value, claim.value]))
        providers = list(dict.fromkeys([existing.provider, source_key]))
        session.add(ConflictRow(entity_id=claim.canonical_player_id,
            category=category, values=values, providers=providers, created_at=now))
        return existing
    row = EvidenceRow(entity_id=claim.canonical_player_id, category=category,
        value=claim.value, provider=source_key, state=claim.state.value,
        source_url=claim.source_url, source_record_id=claim.provider_record_id,
        payload_sha256=claim.payload_sha256, retrieved_at=claim.retrieved_at)
    session.add(row)
    session.flush()
    return row
