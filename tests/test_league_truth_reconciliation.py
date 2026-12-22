from datetime import UTC,datetime,timedelta
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from app.db.base import Base
from app.db.models import LeagueProfileRow
from app.services.league_truth_lock import REQUIRED_FIELDS,TruthEvidence
from app.services.league_truth_reconciliation import reconcile_league_profile
from app.services.yahoo_import import extract_yahoo_league_team_refs,extract_yahoo_free_agent_refs,extract_yahoo_transactions

NOW=datetime(2026,12,22,12,tzinfo=UTC)
def test_league_truth_profile_promotes_only_when_every_fact_is_verified():
    engine=create_engine("sqlite://");Base.metadata.create_all(engine)
    with Session(engine) as s:
        p=LeagueProfileRow(owner_id="tenant-a",provider="yahoo",provider_user_id="u",
            provider_league_id="l1",provider_team_id="8",season=2026,configuration={},
            configuration_hash="a"*64,verification_state="partial",retrieved_at=NOW-timedelta(hours=1))
        s.add(p);s.flush()
        partial=[TruthEvidence(field="league_identity",value="l1",state="verified",source="yahoo",retrieved_at=NOW,league_id="l1",team_id="8",season=2026)]
        profile,audit=reconcile_league_profile(s,owner_id="tenant-a",profile=p,evidence=partial,as_of=NOW)
        assert profile.verification_state=="partial" and audit.status=="block"
        values={"league_identity":"l1","team_identity":"8",
            "scoring_settings":{"configuration_hash":"a"*64,"settings":{}},
            "roster":{"team_id":"8","player_ids":["p1"]},
            "opponent":{"opponent_team_id":"2"},
            "availability":{"player_id":"p1","status":"active"}}
        full=[TruthEvidence(field=f,value=values[f],state="verified",source="yahoo",retrieved_at=NOW,league_id="l1",team_id="8",season=2026) for f in REQUIRED_FIELDS]
        profile,audit=reconcile_league_profile(s,owner_id="tenant-a",profile=p,evidence=full,as_of=NOW)
        assert profile.verification_state=="verified" and audit.status=="allow"
        with pytest.raises(PermissionError):
            reconcile_league_profile(s,owner_id="tenant-b",profile=p,evidence=full,as_of=NOW)
    engine.dispose()

def test_yahoo_extended_parsers_extract_team_free_agent_and_transaction_refs():
    teams={"teams":[{"team_key":"nfl.l.131831.t.8","name":"BRUNO BOYS"}]}
    assert extract_yahoo_league_team_refs(teams)[0]["team_id"]=="8"
    free={"players":[{"player":[{"player_id":"22"},{"name":{"full":"Player"}},{"eligible_positions":[{"position":"RB"}]}]}]}
    assert extract_yahoo_free_agent_refs(free)[0]["eligible_positions"]==["RB"]
    transactions={"transactions":[{"transaction_id":"t1","type":"add","status":"successful"}]}
    assert extract_yahoo_transactions(transactions)[0]["transaction_id"]=="t1"
