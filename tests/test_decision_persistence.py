from datetime import UTC,datetime,timedelta
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from app.db.base import Base
from app.db.predictions import StartSitDecisionRow,WaiverDecisionRow
from app.services.start_sit_accuracy import record_start_sit_decision,record_start_sit_outcome,start_sit_accuracy_report
from app.services.waiver_accuracy import record_waiver_decision,record_waiver_outcome,waiver_accuracy_report

def test_start_sit_decision_and_outcome_are_tenant_scoped_and_postgame():
    engine=create_engine("sqlite://");Base.metadata.create_all(engine)
    now=datetime(2026,12,22,12,tzinfo=UTC);kickoff=now+timedelta(hours=2)
    with Session(engine) as s:
        d=record_start_sit_decision(s,owner_id="tenant-a",issued_at=now,league_truth_verified=True,
            provider="yahoo",league_id="l",season=2026,week=16,season_type="REG",
            recommended_player_id="p1",alternative_player_id="p2",
            recommended_projected_points=20,alternative_projected_points=15,
            lock_at=(now+timedelta(hours=1)).isoformat(),
            recommended_kickoff_at=kickoff.isoformat(),alternative_kickoff_at=kickoff.isoformat())
        with pytest.raises(LookupError):
            record_start_sit_outcome(s,owner_id="tenant-b",decision_id=d.id,
                recommended_actual_points=18,alternative_actual_points=12,
                actual_source="boxscore",source_record_id="g1",retrieved_at=kickoff+timedelta(hours=4),
                scored_at=kickoff+timedelta(hours=4))
        with pytest.raises(ValueError,match="before both games"):
            record_start_sit_outcome(s,owner_id="tenant-a",decision_id=d.id,
                recommended_actual_points=18,alternative_actual_points=12,
                actual_source="boxscore",source_record_id="g1",retrieved_at=kickoff-timedelta(minutes=1),
                scored_at=kickoff+timedelta(hours=4))
        record_start_sit_outcome(s,owner_id="tenant-a",decision_id=d.id,
            recommended_actual_points=18,alternative_actual_points=12,
            actual_source="boxscore",source_record_id="g1",retrieved_at=kickoff+timedelta(hours=4),
            scored_at=kickoff+timedelta(hours=4))
        report=start_sit_accuracy_report(s,owner_id="tenant-a",season=2026)
        assert report["scored_decisions"]==1 and report["preference_accuracy"]==1
    engine.dispose()

def test_waiver_outcomes_require_same_tenant_and_captured_horizon():
    engine=create_engine("sqlite://");Base.metadata.create_all(engine)
    now=datetime(2026,12,22,12,tzinfo=UTC)
    with Session(engine) as s:
        d=record_waiver_decision(s,owner_id="tenant-a",issued_at=now,provider="yahoo",
            league_id="l",season=2026,week=16,season_type="REG",add_player_id="a",
            drop_player_id="b",horizon_weeks=4,evidence_snapshot={"gate":"verified"})
        with pytest.raises(LookupError):
            record_waiver_outcome(s,owner_id="tenant-b",decision_id=d.id,acquired=True,
                add_actual_points=20,drop_actual_points=5,horizon_weeks=2,actual_source="boxscore",
                source_record_id="g1",retrieved_at=now+timedelta(days=7),scored_at=now+timedelta(days=7))
        with pytest.raises(ValueError,match="captured decision horizon"):
            record_waiver_outcome(s,owner_id="tenant-a",decision_id=d.id,acquired=True,
                add_actual_points=20,drop_actual_points=5,horizon_weeks=5,actual_source="boxscore",
                source_record_id="g1",retrieved_at=now+timedelta(days=7),scored_at=now+timedelta(days=7))
        record_waiver_outcome(s,owner_id="tenant-a",decision_id=d.id,acquired=True,
            add_actual_points=20,drop_actual_points=5,horizon_weeks=2,actual_source="boxscore",
            source_record_id="g1",retrieved_at=now+timedelta(days=7),scored_at=now+timedelta(days=7))
        assert waiver_accuracy_report(s,owner_id="tenant-a",season=2026)["scored_outcomes"]==1
    engine.dispose()
