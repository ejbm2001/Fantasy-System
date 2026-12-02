from datetime import UTC, datetime

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.db.base import Base
from app.db.models import PlayerCrosswalkRow
from app.integrations.nflverse_results import WeeklyPlayerResult
from app.services.accuracy_reports import projection_accuracy_report
from app.services.prediction_ledger import record_prediction
from app.services.results_scoring import score_finalized_player_week


@pytest.fixture
def session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        yield db
    engine.dispose()


def add_prediction(session, owner, key, scoring_format="ppr"):
    return record_prediction(
        session,
        owner_id=owner,
        prediction_key=key,
        league_id="league-1",
        season=2026,
        week=14,
        subject_type="player",
        subject_id="canonical-player-1",
        position="RB",
        prediction_type="projection",
        scoring_format=scoring_format,
        predicted_value=17.5,
        confidence=0.8,
        model_version="dna-test-1",
        evidence_snapshot={"source": "test"},
        issued_at=datetime(2026, 12, 1, 12, tzinfo=UTC),
        lock_at=datetime(2026, 12, 6, 13, tzinfo=UTC),
        kickoff_at=datetime(2026, 12, 6, 13, 5, tzinfo=UTC),
    )


def test_weekly_scoring_requires_explicit_final_confirmation(session):
    result = WeeklyPlayerResult(
        player_id="nflverse-123",
        season=2026,
        week=14,
        fantasy_points_ppr=21.0,
        source="nflverse:stats_player_week",
        source_record_id="nflverse:2026:14:nflverse-123",
        retrieved_at=datetime(2026, 12, 10, 12, tzinfo=UTC),
    )
    with pytest.raises(ValueError, match="confirmed final"):
        score_finalized_player_week(session, [result], confirmed_final=False)


def test_weekly_scoring_uses_crosswalk_and_only_ppr_predictions(session):
    session.add(
        PlayerCrosswalkRow(
            provider="nflverse",
            provider_player_id="nflverse-123",
            canonical_player_id="canonical-player-1",
        )
    )
    ppr = add_prediction(session, "tenant-a", "ppr-projection", "ppr")
    custom = add_prediction(session, "tenant-a", "custom-projection", "custom")
    result = WeeklyPlayerResult(
        player_id="nflverse-123",
        season=2026,
        week=14,
        fantasy_points_ppr=21.0,
        source="nflverse:stats_player_week",
        source_record_id="nflverse:2026:14:nflverse-123",
        retrieved_at=datetime(2026, 12, 10, 12, tzinfo=UTC),
    )
    count = score_finalized_player_week(session, [result], confirmed_final=True)
    assert count == 1
    assert ppr.predicted_value == 17.5
    assert custom.id != ppr.id
    assert session.query(__import__(
        "app.db.predictions", fromlist=["PredictionOutcomeRow"]
    ).PredictionOutcomeRow).count() == 1


def test_accuracy_report_is_tenant_scoped(session):
    from app.services.prediction_ledger import record_outcome

    a = add_prediction(session, "tenant-a", "tenant-a-pred")
    b = add_prediction(session, "tenant-b", "tenant-b-pred")
    retrieved = datetime(2026, 12, 10, 12, tzinfo=UTC)
    for row, actual in ((a, 21.0), (b, 99.0)):
        record_outcome(
            session,
            prediction_id=row.id,
            actual_value=actual,
            actual_source="test-feed",
            source_record_id=f"test:{row.id}",
            retrieved_at=retrieved,
            scored_at=retrieved,
        )
    report = projection_accuracy_report(
        session, owner_id="tenant-a", season=2026, week=14, league_id="league-1"
    )
    assert report["count"] == 1
    assert report["mae"] == 3.5
