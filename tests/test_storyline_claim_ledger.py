from datetime import UTC, datetime, timedelta
import pytest
from sqlalchemy import create_engine, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session
from app.db.base import Base
from app.db.models import NFLTeamRow, SourceClaimRelationRow, SourceRegistryRow
from app.db.storyline_repositories import list_source_claims_as_of, relate_source_claims, seed_nfl_teams, store_source_claim

@pytest.fixture
def session():
    engine=create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add(SourceRegistryRow(provider_key="test-outlet",display_name="Test Outlet",source_type="publisher",supported_categories=["injury"],enabled=False))
        db.commit()
        yield db
        db.rollback()
    engine.dispose()

def make_claim(session,**overrides):
    now=datetime(2026,12,18,12,tzinfo=UTC)
    values=dict(source_key="test-outlet",publisher_name="Test Outlet",publisher_url="https://example.com/story/1",
        author_name="Reporter",subject_type="team",subject_id="nfl_team:kc",claim_type="depth_chart",
        evidence_class="reported_fact",claim_text="The team changed its starting lineup.",
        published_at=now-timedelta(minutes=10),captured_at=now)
    values.update(overrides)
    return store_source_claim(session,**values)

def test_seed_all_32_teams_idempotently(session):
    assert seed_nfl_teams(session)==32
    assert seed_nfl_teams(session)==0
    assert len(session.scalars(select(NFLTeamRow)).all())==32

def test_claim_provenance_and_retry_idempotency(session):
    first=make_claim(session); second=make_claim(session)
    assert first.id==second.id and first.author_name=="Reporter"
    assert first.publisher_url=="https://example.com/story/1"

def test_fingerprint_rejects_conflicting_metadata(session):
    make_claim(session)
    with pytest.raises(ValueError,match="different metadata"):
        make_claim(session,evidence_class="verified_fact")

@pytest.mark.parametrize("evidence_class",["unknown","guaranteed",""])
def test_invalid_evidence_class_rejected(session,evidence_class):
    with pytest.raises(ValueError,match="evidence class"):
        make_claim(session,evidence_class=evidence_class)

def test_timestamp_validation(session):
    now=datetime(2026,12,18,12,tzinfo=UTC)
    with pytest.raises(ValueError,match="timezone-aware"):
        make_claim(session,published_at=datetime(2026,12,18,11))
    with pytest.raises(ValueError,match="cannot be after"):
        make_claim(session,published_at=now+timedelta(hours=1),captured_at=now)

def test_as_of_requires_publication_and_capture_before_cutoff(session):
    cutoff=datetime(2026,12,18,12,tzinfo=UTC)
    early=make_claim(session,published_at=cutoff-timedelta(hours=1),captured_at=cutoff-timedelta(minutes=30))
    make_claim(session,publisher_url="https://example.com/future",published_at=cutoff+timedelta(minutes=1),captured_at=cutoff+timedelta(minutes=2))
    make_claim(session,publisher_url="https://example.com/late-capture",published_at=cutoff-timedelta(minutes=1),captured_at=cutoff+timedelta(minutes=1))
    rows=list_source_claims_as_of(session,as_of=cutoff,subject_type="team",subject_id="nfl_team:kc")
    assert [row.id for row in rows]==[early.id]

def test_relations_are_idempotent_and_require_existing_claims(session):
    first=make_claim(session)
    second=make_claim(session,publisher_url="https://other.example/story",claim_text="An independent outlet confirms the role change.")
    relation=relate_source_claims(session,claim_id=second.id,related_claim_id=first.id,relation_type="corroborates")
    again=relate_source_claims(session,claim_id=second.id,related_claim_id=first.id,relation_type="corroborates")
    assert relation.id==again.id
    assert session.scalar(select(SourceClaimRelationRow).where(SourceClaimRelationRow.id==relation.id))

def test_relation_rejects_self_and_invalid_type(session):
    first=make_claim(session)
    with pytest.raises(ValueError,match="itself"):
        relate_source_claims(session,claim_id=first.id,related_claim_id=first.id,relation_type="updates")
    with pytest.raises(ValueError,match="relation type"):
        relate_source_claims(session,claim_id=first.id,related_claim_id="missing",relation_type="gossip")

def test_claim_rows_are_immutable(session):
    row=make_claim(session)
    with pytest.raises(DBAPIError):
        session.execute(text("UPDATE source_claims SET claim_text='edited' WHERE id=:id"),{"id":row.id})
    session.rollback()
    with pytest.raises(DBAPIError):
        session.execute(text("DELETE FROM source_claims WHERE id=:id"),{"id":row.id})
