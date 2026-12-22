from datetime import UTC,datetime
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from app.db.base import Base
from app.db.models import EvidenceRow
from app.services.decision_gate import evaluate_persisted_player_evidence,GateStatus,_REQUIRED

def test_player_evidence_gate_blocks_missing_and_allows_fresh_verified_set():
    engine=create_engine("sqlite://");Base.metadata.create_all(engine)
    now=datetime(2026,12,22,12,tzinfo=UTC)
    with Session(engine) as s:
        blocked=evaluate_persisted_player_evidence(s,["p1"],now=now)["p1"]
        assert blocked.status==GateStatus.BLOCK
        for i,category in enumerate(_REQUIRED):
            s.add(EvidenceRow(entity_id="p1",category=category,value='{"value":1}',provider="feed",state="verified",source_url="https://source",source_record_id=f"r{i}",payload_sha256="a"*64,retrieved_at=now))
        s.flush()
        allowed=evaluate_persisted_player_evidence(s,["p1"],now=now)["p1"]
        assert allowed.status==GateStatus.ALLOW
    engine.dispose()
