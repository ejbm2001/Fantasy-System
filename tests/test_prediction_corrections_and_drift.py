from datetime import UTC,datetime,timedelta
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from app.db.base import Base
from app.db.predictions import PredictionRow,PredictionOutcomeRow
from app.services.prediction_corrections import record_prediction_correction,effective_actual_value
from app.services.source_reliability import SourceForecast,evaluate_source_reliability
from app.services.model_drift import detect_prediction_drift
NOW=datetime(2026,12,22,12,tzinfo=UTC)

def test_prediction_corrections_append_and_update_effective_actual_value():
    engine=create_engine("sqlite://");Base.metadata.create_all(engine)
    with Session(engine) as s:
        p=PredictionRow(owner_id="a",prediction_key="p",league_id="l",season=2026,week=16,season_type="REG",
            subject_type="player",subject_id="x",position="RB",prediction_type="projection",
            scoring_format="ppr",predicted_value=12,confidence=.8,model_version="m",
            evidence_snapshot={"source":"feed"},prediction_digest="a"*64,
            issued_at=NOW-timedelta(hours=3),lock_at=NOW-timedelta(hours=2),kickoff_at=NOW-timedelta(hours=1))
        s.add(p);s.flush()
        o=PredictionOutcomeRow(prediction_id=p.id,actual_value=15,actual_source="feed",source_record_id="box1",
            retrieved_at=NOW,scored_at=NOW)
        s.add(o);s.flush()
        correction=record_prediction_correction(s,owner_id="a",outcome_id=o.id,corrected_value=13,
            correction_reason="provider corrected a stat",actual_source="feed",source_record_id="box2",corrected_at=NOW+timedelta(minutes=1))
        assert correction.previous_value==15 and effective_actual_value(s,outcome=o)==13
        with pytest.raises(LookupError):
            record_prediction_correction(s,owner_id="b",outcome_id=o.id,corrected_value=14,
                correction_reason="bad",actual_source="feed",source_record_id="box3",corrected_at=NOW+timedelta(minutes=2))
    engine.dispose()

def test_source_reliability_and_drift_gates():
    rows=[SourceForecast("feed",10,11,"verified","1") for _ in range(30)]
    assert evaluate_source_reliability(rows).reliability_band=="high"
    report=detect_prediction_drift([2.0]*30,[4.0]*30)
    assert report.drift_detected
