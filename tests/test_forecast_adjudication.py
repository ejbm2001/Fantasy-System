from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.db.base import Base
from app.db.models import ForecastAdjudicationEventRow, SourceClaimRow, SourceForecastEvaluationRow, SourceRegistryRow
from app.services.source_reliability import (
    build_source_scorecard, record_adjudication_event, record_forecast_outcome, score_reliability,
)


@pytest.fixture
def session():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add(SourceRegistryRow(provider_key="reliable-outlet", display_name="Reliable Outlet",
            source_type="publisher", supported_categories=["injury"], enabled=True))
        db.commit()
        yield db
        db.rollback()
    engine.dispose()


def add_forecast(session, index=0, probability=0.8):
    published = datetime(2026, 1, 1, tzinfo=UTC)
    claim = SourceClaimRow(fingerprint=f"{index:064x}", source_key="reliable-outlet",
        publisher_name="Reliable Outlet", publisher_url=f"https://example.com/{index}",
        author_name="Reporter", subject_type="player", subject_id=f"player:{index}",
        claim_type="injury_status", evidence_class="projection", claim_text=f"Forecast {index}",
        published_at=published, captured_at=published, forecast_probability=probability,
        metadata_json={"intake_category": "injury"})
    session.add(claim)
    session.flush()
    target = published + timedelta(days=3)
    evaluation = record_forecast_outcome(session, claim_id=claim.id, actual_outcome=True,
        target_at=target, resolved_at=target + timedelta(hours=1),
        outcome_definition_version="injury-status-v1", baseline_probability=0.6)
    return claim, evaluation, target


def test_wilson_accuracy_and_calibration_bins_have_sample_counts():
    score = score_reliability([0.9] * 20, [True] * 20, minimum_sample=20)
    assert score.accuracy == 1.0
    assert 0 < score.accuracy_ci_lower < 1
    assert score.accuracy_ci_upper == 1.0
    assert score.calibration_bins[0].sample_size == 20
    assert score.calibration_bins[0].observed_rate_ci_lower < 1


def test_disputed_and_overturned_forecasts_are_excluded_from_scorecards(session):
    claims = []
    for index in range(20):
        claim, evaluation, target = add_forecast(session, index)
        claims.append((claim, evaluation, target))
    claim, evaluation, target = claims[0]
    record_adjudication_event(session, claim_id=claim.id, status="disputed", reviewer="reviewer-a",
        reason="Conflicting official report", recorded_at=target + timedelta(days=1),
        evidence_urls=["https://nfl.example.com/official-update"])
    score = build_source_scorecard(session, category="injury", horizon="2-7d",
        source_key="reliable-outlet", author_name="Reporter")
    assert score.sample_size == 19 and score.excluded_disputed == 1
    record_adjudication_event(session, claim_id=claim.id, status="overturned", reviewer="reviewer-b",
        reason="Original report contradicted by official record", recorded_at=target + timedelta(days=2),
        evidence_urls=["https://nfl.example.com/correction"])
    score = build_source_scorecard(session, category="injury", horizon="2-7d", source_key="reliable-outlet")
    assert score.sample_size == 19 and score.excluded_overturned == 1


def test_revised_resolution_is_appended_and_used_without_mutating_evaluation(session):
    claim, evaluation, target = add_forecast(session)
    event = record_adjudication_event(session, claim_id=claim.id, status="disputed", reviewer="reviewer-a",
        reason="Evidence conflict", recorded_at=target + timedelta(days=1),
        evidence_urls=["https://nfl.example.com/update"])
    revised = record_adjudication_event(session, claim_id=claim.id, status="resolved", reviewer="reviewer-b",
        reason="Independent review resolved the conflict", recorded_at=target + timedelta(days=2),
        actual_outcome=False, outcome_definition_version="injury-status-v2")
    assert revised.supersedes_event_id == event.id
    assert session.get(SourceForecastEvaluationRow, evaluation.id).actual_outcome is True
    assert revised.actual_outcome is False
    assert session.scalar(select(ForecastAdjudicationEventRow).where(
        ForecastAdjudicationEventRow.claim_id == claim.id).order_by(
        ForecastAdjudicationEventRow.recorded_at.desc())).id == revised.id


def test_invalid_transitions_and_bad_evidence_are_rejected(session):
    claim, evaluation, target = add_forecast(session)
    with pytest.raises(ValueError, match="invalid adjudication transition"):
        record_adjudication_event(session, claim_id=claim.id, status="overturned", reviewer="reviewer",
            reason="No prior dispute", recorded_at=target + timedelta(days=1),
            evidence_urls=["https://example.com/evidence"])
    with pytest.raises(ValueError, match="HTTP"):
        record_adjudication_event(session, claim_id=claim.id, status="disputed", reviewer="reviewer",
            reason="Disputed", recorded_at=target + timedelta(days=1), evidence_urls=["not-a-url"])


def test_pending_adjudication_excludes_a_previously_resolved_forecast(session):
    claims = [add_forecast(session, index)[0] for index in range(20)]
    target = datetime(2026, 1, 4, tzinfo=UTC)
    record_adjudication_event(session, claim_id=claims[0].id, status="disputed", reviewer="reviewer-a",
        reason="Challenge", recorded_at=target, evidence_urls=["https://example.com/challenge"])
    record_adjudication_event(session, claim_id=claims[0].id, status="resolved", reviewer="reviewer-b",
        reason="Re-adjudicated", recorded_at=target + timedelta(days=1), actual_outcome=False,
        outcome_definition_version="v2")
    score = build_source_scorecard(session, category="injury", horizon="2-7d", source_key="reliable-outlet")
    assert score.sample_size == 20
    assert score.accuracy < 1.0
