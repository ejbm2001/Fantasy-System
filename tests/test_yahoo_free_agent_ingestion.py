from datetime import UTC,datetime,timedelta
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from app.db.base import Base
from app.db.models import LeagueProfileRow,NFLPlayerRow,PlayerCrosswalkRow,YahooRosterPlayerRow
from app.services.yahoo_free_agent_ingestion import ingest_yahoo_free_agents
from app.services.roster_eligibility import evaluate_waiver_transaction
NOW=datetime(2026,12,22,12,tzinfo=UTC)

def test_yahoo_free_agent_ingestion_and_waiver_gate_require_real_roster_and_pool_evidence():
    engine=create_engine("sqlite://");Base.metadata.create_all(engine)
    with Session(engine) as s:
        s.add_all([
            NFLPlayerRow(canonical_player_id="add",full_name="Add Player",position="RB",source_provider="x",source_record_id="a",retrieved_at=NOW),
            NFLPlayerRow(canonical_player_id="drop",full_name="Drop Player",position="RB",source_provider="x",source_record_id="d",retrieved_at=NOW),
            PlayerCrosswalkRow(provider="yahoo",provider_player_id="10",canonical_player_id="add"),
            PlayerCrosswalkRow(provider="yahoo",provider_player_id="20",canonical_player_id="drop"),
        ])
        profile=LeagueProfileRow(owner_id="tenant-a",provider="yahoo",provider_user_id="u",provider_league_id="l",
            provider_team_id="8",season=2026,configuration={},configuration_hash="a"*64,verification_state="verified",retrieved_at=NOW)
        s.add(profile)
        s.add(YahooRosterPlayerRow(owner_id="tenant-a",league_id="l",team_id="8",season=2026,
            canonical_player_id="drop",eligible_positions=["RB"],selected_position="RB",
            verification_state="verified",retrieved_at=NOW))
        s.flush()
        ingested=ingest_yahoo_free_agents(s,owner_id="tenant-a",profile=profile,
            player_refs=[{"player_id":"10","eligible_positions":["RB"]}],retrieved_at=NOW)
        assert ingested["available"][0]["player_id"]=="add"
        result=evaluate_waiver_transaction(s,owner_id="tenant-a",league_id="l",season=2026,
            add_player_id="add",drop_player_id="drop",now=NOW)
        assert result["eligible"]
        blocked=evaluate_waiver_transaction(s,owner_id="tenant-b",league_id="l",season=2026,
            add_player_id="add",drop_player_id="drop",now=NOW)
        assert not blocked["eligible"]
    engine.dispose()
