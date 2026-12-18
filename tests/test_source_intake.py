from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.db.base import Base
from app.db.models import SourceClaimRow, SourceRegistryRow
from app.services.source_intake import SourceIntakeRejected, ingest_registered_claim


@pytest.fixture
def session():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add(
            SourceRegistryRow(
                provider_key="approved-outlet",
                display_name="Approved Outlet",
                source_type="publisher",
                supported_categories=["injury", "roster"],
                enabled=False,
            )
        )
        db.commit()
        yield db
        db.rollback()
    engine.dispose()


def claim_args(**overrides):
    now = datetime(2026, 12, 18, 12, tzinfo=UTC)
    values = {
        "category": "roster",
        "source_key": "approved-outlet",
        "publisher_name": "Approved Outlet",
        "publisher_url": "https://example.com/story/1",
        "author_name": "Reporter",
        "subject_type": "team",
        "subject_id": "nfl_team:kc",
        "claim_type": "depth_chart",
        "evidence_class": "reported_fact",
        "claim_text": "The team changed its starting lineup.",
        "published_at": now - timedelta(minutes=10),
        "captured_at": now,
    }
    values.update(overrides)
    return values


def approve_source(session):
    source = session.scalar(
        select(SourceRegistryRow).where(SourceRegistryRow.provider_key == "approved-outlet")
    )
    source.enabled = True
    session.flush()
    return source


def test_disabled_source_is_rejected(session):
    with pytest.raises(SourceIntakeRejected) as error:
        ingest_registered_claim(session, **claim_args())
    assert error.value.code == "source_not_approved"
    assert session.scalar(select(SourceClaimRow)) is None


def test_unknown_source_is_rejected(session):
    with pytest.raises(SourceIntakeRejected) as error:
        ingest_registered_claim(session, **claim_args(source_key="not-registered"))
    assert error.value.code == "unknown_source"


def test_unsupported_category_is_rejected(session):
    approve_source(session)
    with pytest.raises(SourceIntakeRejected) as error:
        ingest_registered_claim(session, **claim_args(category="gambling"))
    assert error.value.code == "category_not_approved"


def test_publisher_mismatch_is_rejected(session):
    approve_source(session)
    with pytest.raises(SourceIntakeRejected) as error:
        ingest_registered_claim(session, **claim_args(publisher_name="Impersonated Outlet"))
    assert error.value.code == "publisher_mismatch"


def test_approved_source_claim_is_ingested_with_category_provenance(session):
    approve_source(session)
    claim = ingest_registered_claim(
        session, **claim_args(metadata_json={"editorial_section": "NFL"})
    )
    assert claim.source_key == "approved-outlet"
    assert claim.publisher_name == "Approved Outlet"
    assert claim.metadata_json == {
        "editorial_section": "NFL",
        "intake_category": "roster",
    }


def test_metadata_must_be_an_object(session):
    approve_source(session)
    with pytest.raises(SourceIntakeRejected) as error:
        ingest_registered_claim(session, **claim_args(metadata_json=["not", "an", "object"]))
    assert error.value.code == "invalid_metadata"
