from app.services.yahoo_import import extract_yahoo_league_refs,extract_yahoo_user_team_ids
from app.services.yahoo_roster import parse_yahoo_roster_players
from datetime import UTC,datetime
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from app.db.base import Base
from app.db.models import NFLPlayerRow,PlayerCrosswalkRow

def test_yahoo_nested_league_and_team_parsers():
    payload={"fantasy_content":{"users":[{"user":[{"games":[{"game":[{"leagues":[{"league":[{"league_key":"nfl.l.131831","league_id":"131831","name":"Return of the Masters"}]}]}]}]}]}]}}
    assert extract_yahoo_league_refs(payload)[0]["league_id"]=="131831"
    teams={"fantasy_content":{"users":[{"user":[{"games":[{"game":[{"teams":[{"team":[{"team_key":"nfl.l.131831.t.8"}]}]}]}]}]}]}}
    assert extract_yahoo_user_team_ids(teams)=={"131831":"8"}

def test_yahoo_roster_parser_requires_explicit_crosswalk():
    engine=create_engine("sqlite://");Base.metadata.create_all(engine)
    now=datetime(2026,12,22,12,tzinfo=UTC)
    with Session(engine) as s:
        s.add(NFLPlayerRow(canonical_player_id="p",full_name="Player",position="RB",source_provider="feed",source_record_id="r",retrieved_at=now))
        s.add(PlayerCrosswalkRow(provider="yahoo",provider_player_id="42",canonical_player_id="p"));s.flush()
        payload={"players":[{"player":[{"player_id":"42"},{"eligible_positions":[{"position":"RB"},{"position":"W/R/T"}]}]}]}
        parsed=parse_yahoo_roster_players(s,payload)
        assert parsed[0].canonical_player_id=="p"
        assert parsed[0].eligible_positions==["RB","W/R/T"]
    engine.dispose()
