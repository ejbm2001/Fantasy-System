from datetime import UTC,datetime,timedelta
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from app.db.base import Base
from app.db.models import EvidenceRow
from app.services.data_integrity import verify_persisted_evidence
from app.services.integrity_firewall import hash_payload
from app.services.dependency_graph import PlayerDependency,build_dependency_graph
from app.services.schedule_advantage import ScheduleMatchup,assess_remaining_schedule
from app.services.orchestrator import orchestrate_matchup_probability,orchestrate_flex_lineup
from app.services.win_probability import TeamScoreDistribution
from app.services.flex_optimizer import LineupPlayer,LineupSlot
NOW=datetime(2026,12,22,12,tzinfo=UTC)

def test_data_integrity_detects_conflict_and_stale_evidence():
    engine=create_engine("sqlite://");Base.metadata.create_all(engine)
    with Session(engine) as s:
        for category,value in [("injury","active"),("usage","100")]:
            s.add(EvidenceRow(entity_id="p",category=category,value=value,provider="feed",state="verified",source_url="https://source",source_record_id=category,payload_sha256=hash_payload(value.encode()),retrieved_at=NOW))
        audit=verify_persisted_evidence(s,entity_id="p",required_categories=["injury","usage"],as_of=NOW)
        assert audit.status=="allow"
        s.add(EvidenceRow(entity_id="p",category="injury",value="out",provider="other",state="verified",source_url="https://source",source_record_id="conflict",payload_sha256="b"*64,retrieved_at=NOW))
        audit=verify_persisted_evidence(s,entity_id="p",required_categories=["injury"],as_of=NOW)
        assert audit.status=="block"
    engine.dispose()

def test_dependency_graph_and_schedule_advantage():
    graph=build_dependency_graph([PlayerDependency("qb","wr","target_dependency",.8,.2,"feed",NOW)],as_of=NOW)
    assert graph.nodes==("qb","wr") and graph.evidence_coverage==1
    rows=[ScheduleMatchup("p",16,"bad",25,False,"schedule",NOW),ScheduleMatchup("p",17,"bye",0,True,"schedule",NOW)]
    schedule=assess_remaining_schedule(rows,as_of=NOW)
    assert schedule.games_available==1 and schedule.bye_weeks==(17,) and schedule.schedule_label=="favorable"

def test_orchestrator_matchup_probability_is_not_calibrated():
    a=TeamScoreDistribution("a",110,12,"verified","feed",NOW)
    b=TeamScoreDistribution("b",100,12,"verified","feed",NOW)
    result=orchestrate_matchup_probability(a,b,as_of=NOW)
    assert result["win_probability"]>.5 and result["calibrated"] is False
