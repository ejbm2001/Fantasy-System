from datetime import UTC,datetime,timedelta
from types import SimpleNamespace
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from app.db.base import Base
from app.db.models import LeagueProfileRow,NFLPlayerRow
from app.services.roster_eligibility import evaluate_lineup_eligibility,is_lineup_slot_configured,persist_authenticated_yahoo_roster

def setup():
    engine=create_engine("sqlite://")
    Base.metadata.create_all(engine)
    return engine

def test_lineup_slot_must_exist_in_league_settings():
    cfg={"roster_positions":["QB","RB","WR","TE","W/R/T"]}
    assert is_lineup_slot_configured(cfg,"W/R/T")
    assert not is_lineup_slot_configured(cfg,"K")

def test_roster_persistence_is_tenant_scoped_and_slot_checked():
    engine=setup();now=datetime(2026,12,22,12,tzinfo=UTC)
    with Session(engine) as s:
        s.add(NFLPlayerRow(canonical_player_id="p1",full_name="Player One",position="RB",source_provider="x",source_record_id="x1",retrieved_at=now))
        profile=LeagueProfileRow(owner_id="a",provider="yahoo",provider_user_id="u",provider_league_id="l",provider_team_id="8",season=2026,configuration={},configuration_hash="a"*64,verification_state="verified",retrieved_at=now)
        s.add(profile);s.flush()
        player=SimpleNamespace(canonical_player_id="p1",eligible_positions=["RB","W/R/T"],selected_position="RB")
        persist_authenticated_yahoo_roster(s,owner_id="a",profile=profile,players=[player],retrieved_at=now)
        assert evaluate_lineup_eligibility(s,owner_id="a",provider="yahoo",league_id="l",season=2026,player_ids=["p1"],lineup_slot="W/R/T",now=now)["p1"]["status"]=="allow"
        assert evaluate_lineup_eligibility(s,owner_id="b",provider="yahoo",league_id="l",season=2026,player_ids=["p1"],lineup_slot="RB",now=now)["p1"]["status"]=="block"
    engine.dispose()

def test_empty_roster_cannot_overwrite_snapshot():
    engine=setup();now=datetime(2026,12,22,12,tzinfo=UTC)
    with Session(engine) as s:
        profile=LeagueProfileRow(owner_id="a",provider="yahoo",provider_league_id="l",provider_team_id="8",season=2026,configuration={},configuration_hash="a"*64,verification_state="partial",retrieved_at=now)
        s.add(profile);s.flush()
        with pytest.raises(ValueError,match="empty"):
            persist_authenticated_yahoo_roster(s,owner_id="a",profile=profile,players=[],retrieved_at=now)
    engine.dispose()
