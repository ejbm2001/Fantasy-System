from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.db.base import Base
from app.db.models import EvidenceRow, NFLPlayerRow
from app.db.repositories import register_source
from app.services.integrity_firewall import EvidenceCategory, EvidenceState
from app.services.nfl_ingestion import NFLClaim, ingest_nfl_claim

NOW = datetime(2026, 12, 1, 12, tzinfo=UTC)


@pytest.fixture
def session():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add(
            NFLPlayerRow(
                canonical_player_id="nfl:player:1",
                full_name="Test Player",
                position="WR",
                current_team="KC",
                roster_status="active",
                source_provider="seed",
                source_record_id="seed-1",
                retrieved_at=NOW,
            )
        )
        db.flush()
        yield db
    engine.dispose()


def add_source(session, *, enabled=False, categories=None):
    register_source(
        session,
        provider_key="trusted-feed",
        display_name="Test feed",
        source_type="test",
        supported_categories=categories or ["injury", "transaction"],
        enabled=enabled,
    )
    session.flush()


def claim(category=EvidenceCategory.INJURY, value="questionable", **overrides):
    data = {
        "canonical_player_id": "nfl:player:1",
        "category": category,
        "value": value,
        "provider_record_id": "feed-record-1",
        "state": EvidenceState.VERIFIED,
        "retrieved_at": NOW,
    }
    data.update(overrides)
    return NFLClaim(**data)


@pytest.mark.parametrize(
    ("category", "value"),
    [
        (EvidenceCategory.PLAYER_IDENTITY, "Test Player"),
        (EvidenceCategory.TEAM_ASSIGNMENT, "NYJ"),
        (EvidenceCategory.INJURY, "questionable"),
        (EvidenceCategory.GAME_STATUS, "active"),
        (EvidenceCategory.TRANSACTION, "completed"),
        (EvidenceCategory.DEPTH_CHART, "starter"),
        (EvidenceCategory.PROJECTION, "12.5"),
    ],
)
def test_all_required_player_evidence_categories_are_validated_and_persisted(
    session, category, value
):
    add_source(session, enabled=True, categories=[category.value])
    row = ingest_nfl_claim(
        session,
        source_key="trusted-feed",
        claim=claim(category=category, value=value, provider_record_id=f"record-{category.value}"),
        now=NOW,
    )
    assert row.category == category.value
    assert row.state == EvidenceState.VERIFIED.value


@pytest.mark.parametrize(
    ("category", "value"),
    [
        (EvidenceCategory.TEAM_ASSIGNMENT, "NOT_A_TEAM"),
        (EvidenceCategory.DEPTH_CHART, "maybe_starter"),
        (EvidenceCategory.PROJECTION, "NaN"),
        (EvidenceCategory.PROJECTION, "-1"),
        (EvidenceCategory.PLAYER_IDENTITY, "Different Player"),
    ],
)
def test_invalid_category_specific_values_are_rejected(session, category, value):
    add_source(session, enabled=True, categories=[category.value])
    with pytest.raises(ValueError):
        ingest_nfl_claim(
            session,
            source_key="trusted-feed",
            claim=claim(category=category, value=value),
            now=NOW,
        )


def test_disabled_source_cannot_ingest(session):
    add_source(session)
    with pytest.raises(PermissionError, match="not enabled"):
        ingest_nfl_claim(session, source_key="trusted-feed", claim=claim(), now=NOW)


def test_source_must_be_authorized_for_category(session):
    add_source(session, enabled=True, categories=["transaction"])
    with pytest.raises(PermissionError, match="not authorized"):
        ingest_nfl_claim(session, source_key="trusted-feed", claim=claim(), now=NOW)


def test_ingestion_normalizes_availability_and_persists_provenance(session):
    add_source(session, enabled=True)
    row = ingest_nfl_claim(
        session, source_key="trusted-feed", claim=claim(value="Questionable"), now=NOW
    )
    assert row.entity_id == "nfl:player:1"
    assert row.value == "questionable"
    assert row.provider == "trusted-feed"
    assert row.state == "verified"


def test_ingestion_rejects_unknown_player_and_invalid_status(session):
    add_source(session, enabled=True)
    with pytest.raises(ValueError, match="unknown canonical"):
        ingest_nfl_claim(
            session,
            source_key="trusted-feed",
            claim=claim(canonical_player_id="nfl:missing"),
            now=NOW,
        )
    with pytest.raises(ValueError):
        ingest_nfl_claim(session, source_key="trusted-feed", claim=claim(value="maybe"), now=NOW)


def test_stale_and_future_claims_are_rejected(session):
    add_source(session, enabled=True)
    with pytest.raises(ValueError, match="stale"):
        ingest_nfl_claim(
            session,
            source_key="trusted-feed",
            claim=claim(retrieved_at=NOW - timedelta(hours=5)),
            now=NOW,
        )
    with pytest.raises(ValueError, match="future"):
        ingest_nfl_claim(
            session,
            source_key="trusted-feed",
            claim=claim(retrieved_at=NOW + timedelta(minutes=1)),
            now=NOW,
        )


def test_verified_cross_provider_disagreement_is_persisted(session):
    add_source(session, enabled=True)
    ingest_nfl_claim(session, source_key="trusted-feed", claim=claim(), now=NOW)
    register_source(
        session,
        provider_key="second-feed",
        display_name="Second feed",
        source_type="test",
        supported_categories=["injury"],
        enabled=True,
    )
    second = claim(value="out", provider_record_id="second-record")
    row = ingest_nfl_claim(session, source_key="second-feed", claim=second, now=NOW)
    assert row.value == "out"
    from app.db.models import ConflictRow

    conflicts = session.query(ConflictRow).all()
    assert len(conflicts) == 1
    assert conflicts[0].values == ["out", "questionable"]


def test_exact_provider_record_replay_is_idempotent(session):
    add_source(session, enabled=True)
    first = ingest_nfl_claim(session, source_key="trusted-feed", claim=claim(), now=NOW)
    replay = ingest_nfl_claim(session, source_key="trusted-feed", claim=claim(), now=NOW)
    assert replay.id == first.id
    assert session.query(EvidenceRow).count() == 1


def test_provider_record_id_reuse_with_changed_content_is_rejected(session):
    add_source(session, enabled=True)
    ingest_nfl_claim(session, source_key="trusted-feed", claim=claim(), now=NOW)
    changed = claim(value="out")
    with pytest.raises(ValueError, match="reused with different"):
        ingest_nfl_claim(session, source_key="trusted-feed", claim=changed, now=NOW)
