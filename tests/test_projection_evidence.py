import json
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.db.base import Base
from app.db.models import EvidenceRow, PlayerCrosswalkRow, SourceGovernanceRow, SourceRegistryRow
from app.services.decision_engine import ScoringFormat
from app.services.projection_evidence import load_verified_player_projection

NOW = datetime(2026, 12, 7, 15, 0, tzinfo=UTC)


def approve_governance(session, provider):
    session.add(SourceGovernanceRow(
        provider_key=provider, trust_tier="primary_authorized", license_status="confirmed",
        timestamp_semantics="source_observed_at", supported_entity_types=["player"],
        freshness_seconds={"projection": 21600}, policy_version="test-v1",
        reviewed_by="test-operator", review_reference="test://source-approval",
        reviewed_at=NOW - timedelta(days=1), active=True,
    ))
PLAYER_ID = "canonical-player-1"
PROVIDER_PLAYER_ID = "provider-123"


@pytest.fixture
def session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add(
            SourceRegistryRow(
                provider_key="sportsdataio",
                display_name="SportsDataIO",
                source_type="commercial_api",
                supported_categories=["projection"],
                authority_notes="",
                enabled=True,
            )
        )
        approve_governance(db, "sportsdataio")
        db.add(
            PlayerCrosswalkRow(
                provider="sportsdataio",
                provider_player_id=PROVIDER_PLAYER_ID,
                canonical_player_id=PLAYER_ID,
            )
        )
        db.flush()
        yield db
    engine.dispose()


def add_projection(
    session,
    *,
    points=18.5,
    standard_deviation=5.0,
    scoring_format="ppr",
    retrieved_at=None,
    provider="sportsdataio",
    record_id=None,
    state="verified",
    payload_player=PLAYER_ID,
):
    payload = {
        "player_id": payload_player,
        "season": 2026,
        "season_type": "REG",
        "week": 14,
        "scoring_format": scoring_format,
        "projected_points": points,
        "standard_deviation": standard_deviation,
    }
    session.add(
        EvidenceRow(
            entity_type="player",
            entity_id=PLAYER_ID,
            category="projection",
            value=json.dumps(payload),
            provider=provider,
            provider_record_id=record_id or "projection:2026REG:14:provider-123",
            state=state,
            retrieved_at=retrieved_at or NOW - timedelta(minutes=10),
            observed_at=(retrieved_at or NOW - timedelta(minutes=10)) - timedelta(seconds=30),
            source_url="https://provider.example/projections",
            payload_sha256="a" * 64,
        )
    )
    session.flush()


def load(session, **overrides):
    values = {
        "player_id": PLAYER_ID,
        "season": 2026,
        "week": 14,
        "season_type": "REG",
        "scoring_format": ScoringFormat.PPR,
        "now": NOW,
    }
    values.update(overrides)
    return load_verified_player_projection(session, **values)


def test_loads_current_authorized_scoring_format_matched_projection(session):
    add_projection(session, points=18.5, standard_deviation=4.25)
    projection = load(session)
    assert projection.player_id == PLAYER_ID
    assert projection.projected_points == 18.5
    assert projection.standard_deviation == 4.25
    assert projection.source == "sportsdataio"
    assert projection.source_record_id == "projection:2026REG:14:provider-123"


def test_legacy_numeric_projection_is_rejected_as_unqualified(session):
    session.add(
        EvidenceRow(
            entity_type="player",
            entity_id=PLAYER_ID,
            category="projection",
            value="18.5",
            provider="sportsdataio",
            provider_record_id="projection:2026REG:14:provider-123",
            state="verified",
            retrieved_at=NOW - timedelta(minutes=10),
            observed_at=NOW - timedelta(minutes=11),
        )
    )
    session.flush()
    with pytest.raises(ValueError, match="structured scoring-format metadata"):
        load(session)


def test_rejects_stale_or_future_projection(session):
    add_projection(session, retrieved_at=NOW - timedelta(hours=7))
    with pytest.raises(ValueError, match="no current, verified, authorized projection"):
        load(session)

    session.query(EvidenceRow).delete()
    add_projection(session, retrieved_at=NOW + timedelta(minutes=1))
    with pytest.raises(ValueError, match="no current, verified, authorized projection"):
        load(session)


def test_rejects_wrong_scoring_format_or_unavailable_week(session):
    add_projection(session, scoring_format="half_ppr")
    with pytest.raises(ValueError, match="scoring format"):
        load(session)

    session.query(EvidenceRow).delete()
    add_projection(session)
    with pytest.raises(ValueError, match="no current, verified, authorized projection"):
        load(session, week=15)


def test_rejects_unverified_or_disabled_source(session):
    add_projection(session, state="inferred")
    with pytest.raises(ValueError, match="no current, verified, authorized projection"):
        load(session)

    session.query(EvidenceRow).delete()
    session.query(SourceRegistryRow).one().enabled = False
    add_projection(session)
    with pytest.raises(ValueError, match="no current, verified, authorized projection"):
        load(session)


def test_rejects_player_identity_mismatch_and_conflicting_sources(session):
    add_projection(session, payload_player="different-player")
    with pytest.raises(ValueError, match="identity"):
        load(session)

    session.query(EvidenceRow).delete()
    add_projection(session, points=18.5)
    session.add(
        SourceRegistryRow(
            provider_key="other-provider",
            display_name="Other Provider",
            source_type="commercial_api",
            supported_categories=["projection"],
            authority_notes="",
            enabled=True,
        )
    )
    approve_governance(session, "other-provider")
    session.add(
        PlayerCrosswalkRow(
            provider="other-provider",
            provider_player_id="other-123",
            canonical_player_id=PLAYER_ID,
        )
    )
    session.flush()
    add_projection(
        session,
        points=20.0,
        provider="other-provider",
        record_id="projection:2026REG:14:other-123",
    )
    with pytest.raises(ValueError, match="conflicting current projection"):
        load(session)


def test_missing_standard_deviation_is_preserved_not_invented(session):
    add_projection(session, standard_deviation=None)
    assert load(session).standard_deviation is None


def test_kickoff_timestamp_must_be_timezone_aware_when_present(session):
    add_projection(session)
    row = session.query(EvidenceRow).one()
    payload = json.loads(row.value)
    payload["kickoff_at"] = "2026-12-13T13:00:00"
    row.value = json.dumps(payload)
    session.flush()

    with pytest.raises(ValueError, match="kickoff_at must include a timezone"):
        load(session)


def test_kickoff_timestamp_is_normalized_to_utc(session):
    add_projection(session)
    row = session.query(EvidenceRow).one()
    payload = json.loads(row.value)
    payload["kickoff_at"] = "2026-12-13T08:00:00-05:00"
    row.value = json.dumps(payload)
    session.flush()

    assert load(session).kickoff_at == datetime(2026, 12, 13, 13, 0, tzinfo=UTC)


def test_conflicting_provider_kickoff_times_require_review(session):
    add_projection(session)
    first = session.query(EvidenceRow).one()
    first_payload = json.loads(first.value)
    first_payload["kickoff_at"] = "2026-12-13T13:00:00+00:00"
    first.value = json.dumps(first_payload)
    session.add(
        SourceRegistryRow(
            provider_key="other-provider",
            display_name="Other Provider",
            source_type="commercial_api",
            supported_categories=["projection"],
            authority_notes="",
            enabled=True,
        )
    )
    approve_governance(session, "other-provider")
    session.add(
        PlayerCrosswalkRow(
            provider="other-provider",
            provider_player_id="other-123",
            canonical_player_id=PLAYER_ID,
        )
    )
    session.flush()
    add_projection(
        session,
        points=18.5,
        standard_deviation=5.0,
        provider="other-provider",
        record_id="projection:2026REG:14:other-123",
    )
    second = (
        session.query(EvidenceRow)
        .filter(EvidenceRow.provider == "other-provider")
        .one()
    )
    second_payload = json.loads(second.value)
    second_payload["kickoff_at"] = "2026-12-13T14:00:00+00:00"
    second.value = json.dumps(second_payload)
    session.flush()

    with pytest.raises(ValueError, match="conflicting current projection or kickoff"):
        load(session)
