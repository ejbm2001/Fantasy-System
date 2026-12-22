from datetime import UTC,datetime,timedelta
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from app.db.base import Base
from app.db.predictions import StartSitDecisionRow,UserOverrideRow
from app.services.lineup_override import record_lineup_override

NOW=datetime(2026,12,22,12,tzinfo=UTC)

def test_lineup_override_is_tenant_scoped_and_append_only():
    engine=create_engine("sqlite://");Base.metadata.create_all(engine)
    with Session(engine) as s:
        decision=StartSitDecisionRow(owner_id="tenant-a",provider="yahoo",league_id="l",season=2026,
            week=16,season_type="REG",recommended_player_id="p1",alternative_player_id="p2",
            recommended_projected_points=20,alternative_projected_points=15,
            decision_snapshot={"lineup_slot":"FLEX","provider":"yahoo"},
            decision_digest="a"*64,issued_at=NOW)
        s.add(decision);s.flush()
        with pytest.raises(LookupError):
            record_lineup_override(s,owner_id="tenant-b",decision_id=decision.id,
                override_player_id="p3",reason="user choice",created_at=NOW,eligibility_verified=True)
        row=record_lineup_override(s,owner_id="tenant-a",decision_id=decision.id,
            override_player_id="p3",reason="manual matchup preference",created_at=NOW,eligibility_verified=True)
        assert row.original_player_id=="p1" and row.override_player_id=="p3"
        with pytest.raises(ValueError,match="append-only"):
            s.delete(row);s.flush()
    engine.dispose()
