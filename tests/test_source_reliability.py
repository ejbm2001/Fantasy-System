from datetime import UTC, datetime, timedelta
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from app.db.base import Base
from app.db.models import SourceClaimRow, SourceRegistryRow
from app.services.source_reliability import build_source_scorecard, horizon_bucket, record_forecast_outcome, score_reliability

@pytest.fixture
def session():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add(SourceRegistryRow(provider_key="reliable-outlet", display_name="Reliable Outlet", source_type="publisher", supported_categories=["injury"], enabled=True))
        db.commit()
        yield db
        db.rollback()
    engine.dispose()

def add_forecast(session, index=0, *, probability=0.8, author="Reporter", category="injury"):
    published = datetime(2026, 1, 1, tzinfo=UTC)
    claim = SourceClaimRow(fingerprint=f"{index:064x}", source_key="reliable-outlet", publisher_name="Reliable Outlet", publisher_url=f"https://example.com/{index}", author_name=author, subject_type="player", subject_id=f"player:{index}", claim_type="injury_status", evidence_class="projection", claim_text=f"Forecast {index}", published_at=published, captured_at=published, forecast_probability=probability, metadata_json={"intake_category": category})
    session.add(claim)
    session.flush()
    return claim

def test_horizon_buckets():
    start = datetime(2026, 1, 1, tzinfo=UTC)
    assert horizon_bucket(start, start + timedelta(hours=12)) == "0-1d"
    assert horizon_bucket(start, start + timedelta(days=3)) == "2-7d"
    assert horizon_bucket(start, start + timedelta(days=20)) == "8-30d"
    assert horizon_bucket(start, start + timedelta(days=45)) == "31d+"
    with pytest.raises(ValueError, match="precede"): horizon_bucket(start, start - timedelta(seconds=1))

def test_metrics_and_paired_baseline():
    score = score_reliability([0.9,0.8,0.2,0.1], [True,True,False,False], baseline_probabilities=[0.6,0.6,0.4,0.4], minimum_sample=4)
    assert score.status == "measured" and score.accuracy == 1.0
    assert score.brier_score < score.baseline_brier_score
    assert score.brier_improvement > 0 and score.log_loss > 0 and score.calibration_error >= 0

def test_small_sample_is_not_rated():
    score = score_reliability([0.99], [True])
    assert score.status == "insufficient_sample" and "do not assign" in score.note

def test_record_outcome_and_source_analyst_scorecard(session):
    for i in range(20):
        claim = add_forecast(session, i, probability=0.9)
        target = claim.published_at + timedelta(days=3)
        evaluation = record_forecast_outcome(session, claim_id=claim.id, actual_outcome=True, target_at=target, resolved_at=target+timedelta(hours=1), outcome_definition_version="injury-status-v1", baseline_probability=0.6)
        assert evaluation.source_key == "reliable-outlet" and evaluation.author_name == "Reporter" and evaluation.horizon_bucket == "2-7d"
        assert record_forecast_outcome(session, claim_id=claim.id, actual_outcome=True, target_at=target, resolved_at=target+timedelta(hours=1), outcome_definition_version="injury-status-v1", baseline_probability=0.6).id == evaluation.id
    score = build_source_scorecard(session, category="injury", horizon="2-7d", source_key="reliable-outlet", author_name="Reporter")
    assert score.status == "measured" and score.sample_size == 20 and score.brier_improvement > 0
    assert build_source_scorecard(session, category="roster", horizon="2-7d", source_key="reliable-outlet").status == "insufficient_sample"

def test_outcome_rejects_unlocked_or_invalid_forecast(session):
    claim = add_forecast(session, probability=None)
    target = claim.published_at + timedelta(days=1)
    with pytest.raises(ValueError, match="locked forecast"):
        record_forecast_outcome(session, claim_id=claim.id, actual_outcome=True, target_at=target, resolved_at=target, outcome_definition_version="v1")
