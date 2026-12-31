from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.db.base import Base
from app.db.models import EvidenceRow, SourceGovernanceRow, SourceRegistryRow
from app.services.decision_gate import (
    REQUIRED_PLAYER_DECISION_CATEGORIES,
    GateStatus,
    evaluate_persisted_player_evidence,
)


@pytest.fixture
def session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        yield db
        db.rollback()
    engine.dispose()


def add_complete_evidence(session, player_id, *, retrieved_at=None, prefix="feed"):
    timestamp = retrieved_at or datetime.now(UTC)
    source = session.scalar(
        select(SourceRegistryRow).where(SourceRegistryRow.provider_key == "trusted-feed")
    )
    if source is None:
        session.add(
            SourceRegistryRow(
                provider_key="trusted-feed",
                display_name="Trusted Feed",
                source_type="api",
                supported_categories=sorted(
                    category.value for category in REQUIRED_PLAYER_DECISION_CATEGORIES
                ),
                authority_notes="Enabled test source",
                enabled=True,
            )
        )
        session.flush()
    if session.get(SourceGovernanceRow, "trusted-feed") is None:
        session.add(SourceGovernanceRow(
            provider_key="trusted-feed", trust_tier="primary_authorized",
            license_status="confirmed", timestamp_semantics="source_observed_at",
            supported_entity_types=["player"],
            freshness_seconds={category.value: 86400 for category in REQUIRED_PLAYER_DECISION_CATEGORIES},
            policy_version="test-v1", reviewed_by="test-operator",
            review_reference="test://source-approval",
            reviewed_at=datetime.now(UTC) - timedelta(days=1), active=True,
        ))
        session.flush()
    categories = sorted(REQUIRED_PLAYER_DECISION_CATEGORIES, key=lambda item: item.value)
    for index, category in enumerate(categories):
        session.add(
            EvidenceRow(
                entity_type="player",
                entity_id=player_id,
                category=category.value,
                value=f"value-{category.value}",
                provider="trusted-feed",
                provider_record_id=f"{prefix}-{index}",
                state="verified",
                retrieved_at=timestamp,
                observed_at=timestamp - timedelta(seconds=30),
            )
        )
    session.commit()


def test_persisted_gate_allows_each_player_only_with_all_current_verified_categories(session):
    add_complete_evidence(session, "nfl:player:1", prefix="one")
    add_complete_evidence(session, "nfl:player:2", prefix="two")

    results = evaluate_persisted_player_evidence(
        session,
        ["nfl:player:1", "nfl:player:2"],
    )

    assert set(results) == {"nfl:player:1", "nfl:player:2"}
    assert all(result.status == GateStatus.ALLOW for result in results.values())


def test_persisted_gate_blocks_when_any_required_category_is_missing(session):
    add_complete_evidence(session, "nfl:player:1")
    row = session.scalar(
        select(EvidenceRow).where(
            EvidenceRow.entity_id == "nfl:player:1",
            EvidenceRow.category == "injury",
        )
    )
    session.delete(row)
    session.commit()

    result = evaluate_persisted_player_evidence(session, ["nfl:player:1"])["nfl:player:1"]

    assert result.status == GateStatus.BLOCK
    assert any("injury" in reason for reason in result.reasons)


def test_other_player_evidence_cannot_satisfy_target_player(session):
    add_complete_evidence(session, "nfl:player:other")

    result = evaluate_persisted_player_evidence(session, ["nfl:player:target"])["nfl:player:target"]

    assert result.status == GateStatus.BLOCK
    assert len(result.reasons) == 2 * len(REQUIRED_PLAYER_DECISION_CATEGORIES)
    assert all("source_not_enabled" in reason for reason in result.reasons if "source_not_enabled" in reason)


def test_persisted_gate_blocks_stale_and_unverified_evidence(session):
    add_complete_evidence(
        session,
        "nfl:player:1",
        retrieved_at=datetime.now(UTC) - timedelta(days=2),
    )
    result = evaluate_persisted_player_evidence(session, ["nfl:player:1"])["nfl:player:1"]
    assert result.status == GateStatus.BLOCK

    session.execute(
        EvidenceRow.__table__.update()
        .where(EvidenceRow.entity_id == "nfl:player:1")
        .values(state="inferred", retrieved_at=datetime.now(UTC))
    )
    session.commit()
    result = evaluate_persisted_player_evidence(session, ["nfl:player:1"])["nfl:player:1"]
    assert result.status == GateStatus.BLOCK


def test_persisted_gate_blocks_conflicting_verified_claims(session):
    add_complete_evidence(session, "nfl:player:1")
    session.add(
        SourceRegistryRow(
            provider_key="second-trusted-feed",
            display_name="Second Trusted Feed",
            source_type="api",
            supported_categories=["team_assignment"],
            authority_notes="Enabled conflict test source",
            enabled=True,
        )
    )
    session.add(SourceGovernanceRow(
        provider_key="second-trusted-feed", trust_tier="primary_authorized",
        license_status="confirmed", timestamp_semantics="source_observed_at",
        supported_entity_types=["player"], freshness_seconds={"team_assignment": 86400},
        policy_version="test-v1", reviewed_by="test-operator",
        review_reference="test://source-approval",
        reviewed_at=datetime.now(UTC) - timedelta(days=1), active=True,
    ))
    session.add(
        EvidenceRow(
            entity_type="player",
            entity_id="nfl:player:1",
            category="team_assignment",
            value="different-team",
            provider="second-trusted-feed",
            provider_record_id="conflict-1",
            state="verified",
            retrieved_at=datetime.now(UTC),
            observed_at=datetime.now(UTC) - timedelta(seconds=30),
        )
    )
    session.commit()

    result = evaluate_persisted_player_evidence(session, ["nfl:player:1"])["nfl:player:1"]

    assert result.status == GateStatus.BLOCK
    assert any("conflicting" in reason for reason in result.reasons)


@pytest.mark.parametrize("player_ids", [[], [""], ["nfl:player:1", "nfl:player:1"]])
def test_persisted_gate_rejects_empty_or_duplicate_player_ids(session, player_ids):
    with pytest.raises(ValueError, match="valid canonical player IDs"):
        evaluate_persisted_player_evidence(session, player_ids)


def test_disabled_or_unregistered_source_cannot_supply_verified_evidence(session):
    add_complete_evidence(session, "nfl:player:1")
    session.execute(
        SourceRegistryRow.__table__.update()
        .where(SourceRegistryRow.provider_key == "trusted-feed")
        .values(enabled=False)
    )
    session.commit()

    result = evaluate_persisted_player_evidence(session, ["nfl:player:1"])["nfl:player:1"]

    assert result.status == GateStatus.BLOCK
    assert len(result.reasons) == len(REQUIRED_PLAYER_DECISION_CATEGORIES)
