import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.db.base import Base
from app.db.models import EvidenceRow, NFLPlayerRow
from app.db.repositories import register_source
from app.services.gridiron_ingestion import ingest_gridiron_projections
from app.services.integrity_firewall import EvidenceCategory, EvidenceState
from app.services.nfl_provider_contract import NormalizedNFLProjection

NOW = datetime(2026, 12, 17, 19, tzinfo=UTC)


@pytest.fixture
def session():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add(
            NFLPlayerRow(
                canonical_player_id="nfl:player:123",
                full_name="Test Player",
                position="WR",
                current_team="KC",
                roster_status="active",
                source_provider="seed",
                source_record_id="seed-123",
                retrieved_at=NOW,
            )
        )
        db.flush()
        yield db
    engine.dispose()


def add_gridiron_source(session, *, enabled=True, categories=None):
    register_source(
        session,
        provider_key="gridiron",
        display_name="GridIron Data",
        source_type="projection",
        supported_categories=categories or [EvidenceCategory.PROJECTION.value],
        authority_notes="Projection-only prototype; inferred model output.",
        enabled=enabled,
    )
    session.flush()


def projection(
    *,
    player_id="nfl:player:123",
    retrieved_at=NOW,
    published_at=None,
    projected_points=Decimal("15.25"),
    provider_record_id="projection:2026REG:16:espn:123:rev:one",
):
    return NormalizedNFLProjection(
        canonical_player_id=player_id,
        provider_record_id=provider_record_id,
        season=2026,
        season_type="REG",
        week=16,
        scoring_format="half_ppr",
        projected_points=projected_points,
        published_at=published_at or retrieved_at - timedelta(minutes=30),
        retrieved_at=retrieved_at,
        kickoff_at=NOW + timedelta(days=3),
        provider_version="gridiron-v1.2",
    )


def test_gridiron_projection_ingests_through_guarded_path_and_preserves_provenance(session):
    add_gridiron_source(session)
    rows = ingest_gridiron_projections(session, [projection()], now=NOW)

    assert len(rows) == 1
    row = rows[0]
    payload = json.loads(row.value)
    assert row.category == EvidenceCategory.PROJECTION.value
    assert row.provider == "gridiron"
    assert row.state == EvidenceState.INFERRED.value
    assert payload["projected_points"] == 15.25
    assert payload["scoring_format"] == "half_ppr"
    assert payload["published_at"] == (NOW - timedelta(minutes=30)).isoformat()
    assert payload["kickoff_at"] == (NOW + timedelta(days=3)).isoformat()
    assert payload["provider_version"] == "gridiron-v1.2"
    assert payload["season"] == 2026
    assert payload["week"] == 16
    assert session.query(EvidenceRow).count() == 1


def test_gridiron_projection_cannot_ingest_from_disabled_source(session):
    add_gridiron_source(session, enabled=False)
    with pytest.raises(PermissionError, match="not enabled"):
        ingest_gridiron_projections(session, [projection()], now=NOW)


def test_gridiron_projection_requires_category_authorization(session):
    add_gridiron_source(session, categories=[EvidenceCategory.INJURY.value])
    with pytest.raises(PermissionError, match="not authorized"):
        ingest_gridiron_projections(session, [projection()], now=NOW)


def test_gridiron_projection_rejects_unknown_canonical_player(session):
    add_gridiron_source(session)
    with pytest.raises(ValueError, match="unknown canonical"):
        ingest_gridiron_projections(
            session,
            [projection(player_id="nfl:missing")],
            now=NOW,
        )


def test_gridiron_projection_batch_rolls_back_all_rows_when_later_row_is_invalid(session):
    add_gridiron_source(session)
    valid_first = projection(provider_record_id="projection:2026REG:16:batch:valid-first")
    invalid_second = projection(
        player_id="nfl:missing",
        provider_record_id="projection:2026REG:16:batch:invalid-second",
    )

    with pytest.raises(ValueError, match="unknown canonical"):
        ingest_gridiron_projections(
            session,
            [valid_first, invalid_second],
            now=NOW,
        )

    assert session.query(EvidenceRow).count() == 0

    # The savepoint rollback must leave the caller's outer transaction usable.
    recovered = ingest_gridiron_projections(
        session,
        [projection(provider_record_id="projection:2026REG:16:batch:recovery")],
        now=NOW,
    )
    assert len(recovered) == 1
    assert session.query(EvidenceRow).count() == 1


def test_gridiron_projection_rejects_stale_retrieval_timestamp(session):
    add_gridiron_source(session)
    stale = projection(retrieved_at=NOW - timedelta(days=2))
    with pytest.raises(ValueError, match="stale"):
        ingest_gridiron_projections(session, [stale], now=NOW)



def test_gridiron_projection_rejects_publication_timestamp_after_retrieval():
    with pytest.raises(ValueError, match="published_at"):
        projection(
            retrieved_at=NOW - timedelta(hours=1),
            published_at=NOW,
        )



def test_gridiron_projection_exact_replay_is_idempotent(session):
    add_gridiron_source(session)
    first = ingest_gridiron_projections(session, [projection()], now=NOW)
    replay = ingest_gridiron_projections(session, [projection()], now=NOW)

    assert replay[0].id == first[0].id
    assert session.query(EvidenceRow).count() == 1


def test_gridiron_projection_record_id_reuse_with_changed_content_is_rejected(session):
    add_gridiron_source(session)
    ingest_gridiron_projections(session, [projection()], now=NOW)

    with pytest.raises(ValueError, match="reused with different claim content"):
        ingest_gridiron_projections(
            session,
            [projection(projected_points=Decimal("18.75"))],
            now=NOW,
        )

    assert session.query(EvidenceRow).count() == 1



def test_gridiron_projection_published_revision_is_stored_as_new_evidence(session):
    add_gridiron_source(session)
    first = projection()
    revised = projection(
        published_at=NOW - timedelta(minutes=15),
        projected_points=Decimal("18.75"),
        provider_record_id="projection:2026REG:16:espn:123:rev:two",
    )

    first_rows = ingest_gridiron_projections(session, [first], now=NOW)
    revised_rows = ingest_gridiron_projections(session, [revised], now=NOW)

    assert first_rows[0].id != revised_rows[0].id
    assert json.loads(first_rows[0].value)["projected_points"] == 15.25
    assert json.loads(revised_rows[0].value)["projected_points"] == 18.75
    assert session.query(EvidenceRow).count() == 2
