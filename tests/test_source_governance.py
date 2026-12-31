from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.db.base import Base
from app.db.models import SourceGovernanceRow, SourceRegistryRow
from app.services.source_governance import evaluate_source_eligibility

NOW = datetime(2026, 12, 30, 16, tzinfo=UTC)


@pytest.fixture
def session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add(SourceRegistryRow(
            provider_key="provider-a", display_name="Provider A", source_type="api",
            supported_categories=["projection"], authority_notes="", enabled=True,
        ))
        db.flush()
        yield db
    engine.dispose()


def approve(session, **overrides):
    values = dict(
        provider_key="provider-a", trust_tier="primary_authorized",
        license_status="confirmed", timestamp_semantics="source_observed_at",
        supported_entity_types=["player"], freshness_seconds={"projection": 3600},
        policy_version="v1", reviewed_by="operator",
        review_reference="internal-review-2026-12", reviewed_at=NOW - timedelta(days=1),
        active=True,
    )
    values.update(overrides)
    session.add(SourceGovernanceRow(**values))
    session.flush()


def evaluate(session, *, observed=NOW-timedelta(minutes=10), retrieved=NOW-timedelta(minutes=5)):
    return evaluate_source_eligibility(
        session, provider_key="provider-a", category="projection", entity_type="player",
        observed_at=observed, retrieved_at=retrieved, now=NOW,
    )


def test_requires_explicit_operator_reviewed_governance(session):
    result = evaluate(session)
    assert not result.eligible
    assert result.reason == "source_governance_not_active"


def test_allows_only_reviewed_licensed_fresh_point_in_time_source(session):
    approve(session)
    result = evaluate(session)
    assert result.eligible
    assert result.reason == "eligible"


@pytest.mark.parametrize(("changes", "reason"), [
    ({"trust_tier": "unknown"}, "source_trust_tier_not_authorized"),
    ({"license_status": "unknown"}, "source_license_not_confirmed"),
    ({"timestamp_semantics": "retrieved_only"}, "source_timestamp_semantics_not_point_in_time"),
    ({"supported_entity_types": ["team"]}, "source_entity_type_not_covered"),
    ({"freshness_seconds": {}}, "source_freshness_policy_missing"),
    ({"active": False}, "source_governance_not_active"),
])
def test_policy_rejections_fail_closed(session, changes, reason):
    approve(session, **changes)
    result = evaluate(session)
    assert not result.eligible
    assert result.reason == reason


def test_requires_source_observation_timestamp(session):
    approve(session)
    result = evaluate(session, observed=None)
    assert not result.eligible
    assert result.reason == "source_observation_timestamp_missing"


def test_rejects_stale_and_future_observations(session):
    approve(session)
    stale = evaluate(session, observed=NOW-timedelta(hours=2))
    assert not stale.eligible
    assert stale.reason == "source_observation_stale"
    future = evaluate(session, observed=NOW+timedelta(minutes=1))
    assert not future.eligible
    assert future.reason == "source_observed_after_retrieval"


def test_rejects_disabled_source_and_future_policy_review(session):
    approve(session)
    session.scalar(select(SourceRegistryRow).where(SourceRegistryRow.provider_key == "provider-a")).enabled = False
    assert evaluate(session).reason == "source_not_enabled"
    session.scalar(select(SourceRegistryRow).where(SourceRegistryRow.provider_key == "provider-a")).enabled = True
    policy = session.get(SourceGovernanceRow, "provider-a")
    policy.reviewed_at = NOW + timedelta(minutes=1)
    assert evaluate(session).reason == "source_policy_review_future_dated"


def test_invalid_retrieval_time_is_rejected_as_future(session):
    approve(session)
    result = evaluate(session, retrieved=NOW+timedelta(seconds=1))
    assert not result.eligible
    assert result.reason == "source_evidence_future_dated"
