from datetime import UTC,datetime,timedelta
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from app.db.base import Base
from app.db.models import SourceRegistryRow
from app.db.predictions import PredictionRow
from app.services.actual_stats_ingestion import ingest_actual_player_stats
from app.services.verified_outcome_capture import capture_prediction_outcome_from_evidence

def test_prediction_outcome_requires_persisted_verified_actual_stats():
    engine=create_engine("sqlite://");Base.metadata.create_all(engine)
    kickoff=datetime(2026,12,22,12,tzinfo=UTC)
    with Session(engine) as s:
        s.add(SourceRegistryRow(provider_key="stats-feed",display_name="Stats",source_type="boxscore",
            supported_categories=["actual_stats"],enabled=True))
        p=PredictionRow(owner_id="tenant-a",prediction_key="k",league_id="l",season=2026,week=16,
            season_type="REG",subject_type="player",subject_id="p1",position="RB",
            prediction_type="projection",scoring_format="ppr",predicted_value=12,confidence=.8,
            model_version="m",evidence_snapshot={"source":"feed"},prediction_digest="a"*64,
            issued_at=kickoff-timedelta(hours=2),lock_at=kickoff,kickoff_at=kickoff)
        s.add(p);s.flush()
        with pytest.raises(LookupError):
            capture_prediction_outcome_from_evidence(s,owner_id="tenant-a",prediction_id=p.id,
                source_record_id="box-1",scored_at=kickoff+timedelta(hours=4))
        ingest_actual_player_stats(s,provider="stats-feed",player_id="p1",season=2026,week=16,
            season_type="REG",scoring_format="ppr",actual_points=18,source_record_id="box-1",
            retrieved_at=kickoff+timedelta(hours=3),source_url="https://provider.invalid/stats")
        outcome=capture_prediction_outcome_from_evidence(s,owner_id="tenant-a",prediction_id=p.id,
            source_record_id="box-1",scored_at=kickoff+timedelta(hours=4))
        assert outcome.actual_value==18 and outcome.actual_source=="stats-feed"
    engine.dispose()
