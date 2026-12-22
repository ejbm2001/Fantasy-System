from datetime import UTC,datetime
import hashlib,json
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from app.db.base import Base
from app.db.models import LeagueProfileRow,NFLPlayerRow,PlayerCrosswalkRow,EvidenceRow
from app.services import yahoo_league_reconciliation as reconciliation
from app.services.yahoo_league_reconciliation import reconcile_yahoo_league_profile

NOW=datetime(2026,12,22,12,tzinfo=UTC)

def _configuration():
    settings={"scoring_type":"head","roster_positions":["RB"]}
    cfg={"league_name":"Return of Fixture","scoring_settings":"head",
         "roster_positions":["RB"],"settings":settings,"league_key":"nfl.l.131831"}
    digest=hashlib.sha256(json.dumps(cfg,sort_keys=True,separators=(",",":"),default=str).encode()).hexdigest()
    return cfg,digest

def test_yahoo_league_reconciliation_promotes_only_with_complete_fresh_facts(monkeypatch):
    engine=create_engine("sqlite://");Base.metadata.create_all(engine)
    cfg,digest=_configuration()
    with Session(engine) as s:
        s.add(NFLPlayerRow(canonical_player_id="p1",full_name="Player One",position="RB",
            source_provider="seed",source_record_id="seed1",retrieved_at=NOW))
        s.add(PlayerCrosswalkRow(provider="yahoo",provider_player_id="1",canonical_player_id="p1"))
        profile=LeagueProfileRow(owner_id="tenant-a",provider="yahoo",provider_user_id="yu",
            provider_league_id="131831",provider_team_id="8",season=2026,configuration=cfg,
            configuration_hash=digest,verification_state="partial",retrieved_at=NOW)
        s.add(profile)
        for category,value in [("injury","active"),("game_status","active")]:
            s.add(EvidenceRow(entity_id="p1",category=category,value=value,provider="stats",
                state="verified",source_url="https://provider",source_record_id=category,
                payload_sha256="a"*64,retrieved_at=NOW))
        s.flush()
        monkeypatch.setattr(reconciliation,"fetch_yahoo_league",lambda *a:{"fantasy_content":{"league":{"league_key":"nfl.l.131831","league_id":"131831","season":"2026","name":"Return of Fixture","settings":cfg["settings"]}}})
        monkeypatch.setattr(reconciliation,"fetch_yahoo_league_teams",lambda *a:{"teams":[{"team_key":"nfl.l.131831.t.8"},{"team_key":"nfl.l.131831.t.2"}]})
        monkeypatch.setattr(reconciliation,"fetch_yahoo_league_scoreboard",lambda *a:{"matchups":[{"matchup":{"teams":{"team":[{"team_key":"nfl.l.131831.t.8"},{"team_key":"nfl.l.131831.t.2"}]}}}]})
        monkeypatch.setattr(reconciliation,"fetch_yahoo_team_roster",lambda *a:{"players":[{"player":[{"player_id":"1"},{"eligible_positions":[{"position":"RB"}]}]}]})
        result=reconcile_yahoo_league_profile(s,owner_id="tenant-a",profile=profile,access_token="test",week=16,now=NOW)
        assert result["status"]=="allow"
        assert result["verification_state"]=="verified"
        assert result["opponent_team_id"]=="2"
    engine.dispose()

def test_yahoo_reconciliation_stays_partial_when_availability_is_missing(monkeypatch):
    engine=create_engine("sqlite://");Base.metadata.create_all(engine)
    cfg,digest=_configuration()
    with Session(engine) as s:
        s.add(NFLPlayerRow(canonical_player_id="p1",full_name="Player One",position="RB",source_provider="seed",source_record_id="seed1",retrieved_at=NOW))
        s.add(PlayerCrosswalkRow(provider="yahoo",provider_player_id="1",canonical_player_id="p1"))
        profile=LeagueProfileRow(owner_id="tenant-a",provider="yahoo",provider_user_id="yu",provider_league_id="131831",provider_team_id="8",season=2026,configuration=cfg,configuration_hash=digest,verification_state="partial",retrieved_at=NOW)
        s.add(profile);s.flush()
        monkeypatch.setattr(reconciliation,"fetch_yahoo_league",lambda *a:{"fantasy_content":{"league":{"league_key":"nfl.l.131831","league_id":"131831","season":"2026","name":"Return of Fixture","settings":cfg["settings"]}}})
        monkeypatch.setattr(reconciliation,"fetch_yahoo_league_teams",lambda *a:{"teams":[{"team_key":"nfl.l.131831.t.8"},{"team_key":"nfl.l.131831.t.2"}]})
        monkeypatch.setattr(reconciliation,"fetch_yahoo_league_scoreboard",lambda *a:{"matchups":[{"matchup":{"teams":{"team":[{"team_key":"nfl.l.131831.t.8"},{"team_key":"nfl.l.131831.t.2"}]}}}]})
        monkeypatch.setattr(reconciliation,"fetch_yahoo_team_roster",lambda *a:{"players":[{"player":[{"player_id":"1"},{"eligible_positions":[{"position":"RB"}]}]}]})
        result=reconcile_yahoo_league_profile(s,owner_id="tenant-a",profile=profile,access_token="test",week=16,now=NOW)
        assert result["status"]=="block"
        assert result["verification_state"]=="partial"
        assert "availability" in result["missing_fields"]
    engine.dispose()
