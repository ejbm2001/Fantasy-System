from datetime import UTC, datetime

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from app.db.base import Base
from app.db.models import ConflictRow, EvidenceRow, PlayerCrosswalkRow
from app.db.repositories import store_conflict, store_crosswalk, store_evidence
from app.services.integrity_firewall import (
    ConflictLedger,
    EvidenceCategory,
    EvidenceRecord,
    EvidenceState,
)


@pytest.fixture
def session():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        yield db
        db.rollback()
    engine.dispose()


def test_evidence_is_persisted_with_provenance(session):
    record = EvidenceRecord(
        entity_type="player",
        entity_id="nfl:123",
        category=EvidenceCategory.INJURY,
        value="questionable",
        provider="feed-a",
        provider_record_id="p-123",
        state=EvidenceState.VERIFIED,
        retrieved_at=datetime(2026, 12, 1, 12, tzinfo=UTC),
    )
    row = store_evidence(session, record)
    stored = session.scalar(select(EvidenceRow).where(EvidenceRow.id == row.id))
    assert stored is not None
    assert stored.provider == "feed-a"
    assert stored.value == "questionable"


def test_crosswalk_is_idempotent_and_rejects_collision(session):
    first = store_crosswalk(
        session, provider="Yahoo", provider_player_id="7", canonical_player_id="nfl:7"
    )
    second = store_crosswalk(
        session, provider="yahoo", provider_player_id="7", canonical_player_id="nfl:7"
    )
    assert first.id == second.id
    with pytest.raises(ValueError, match="identity collision"):
        store_crosswalk(
            session, provider="yahoo", provider_player_id="7", canonical_player_id="nfl:8"
        )
    assert session.scalar(select(func.count()).select_from(PlayerCrosswalkRow)) == 1


def test_conflict_is_persisted_for_audit(session):
    ledger = ConflictLedger()
    first = EvidenceRecord(
        entity_type="player",
        entity_id="nfl:123",
        category=EvidenceCategory.TEAM_ASSIGNMENT,
        value="KC",
        provider="feed-a",
        provider_record_id="a-1",
        state=EvidenceState.VERIFIED,
        retrieved_at=datetime(2026, 12, 1, 12, tzinfo=UTC),
    )
    second = first.model_copy(update={"value": "DEN", "provider": "feed-b"})
    ledger.add(first)
    conflict = ledger.add(second)
    assert conflict is not None
    row = store_conflict(session, conflict)
    stored = session.scalar(select(ConflictRow).where(ConflictRow.id == row.id))
    assert stored is not None
    assert stored.values == ["DEN", "KC"]
    assert stored.providers == ["feed-a", "feed-b"]
