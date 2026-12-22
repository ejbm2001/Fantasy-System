from datetime import UTC,datetime,timedelta
from types import SimpleNamespace
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from pydantic import SecretStr
from app.db.base import Base
from app.db.models import SourceRegistryRow
from app.services.autopilot_policy import AutopilotMode,AutopilotRequest,evaluate_autopilot_permission
from app.services.lineup_override import LineupOverride,validate_lineup_override
from app.services.opponent_surge import OpponentProjectionSnapshot,detect_opponent_surge
from app.services.weekly_priority_adds import build_weekly_priority_adds
from app.services.waiver_ranker import WaiverCandidate
from app.services.self_diagnostics import run_system_diagnostics
NOW=datetime(2026,12,22,12,tzinfo=UTC)

def test_autopilot_requires_every_gate_and_never_claims_write_execution():
    req=AutopilotRequest("wrt_override",AutopilotMode.BALANCED,True,True,True,True,True,True)
    result=evaluate_autopilot_permission(req)
    assert result.permitted and not result.execution_supported
    blocked=evaluate_autopilot_permission(AutopilotRequest("wrt_override",AutopilotMode.BALANCED,False,True,True,True,True,True))
    assert not blocked.permitted

def test_user_override_is_explicit_and_auditable():
    record=LineupOverride("tenant","league",16,"FLEX","p1","p2","manual matchup preference",True,NOW)
    assert validate_lineup_override(record)["original_recommendation_preserved"]
    with pytest.raises(PermissionError):
        validate_lineup_override(LineupOverride("tenant","league",16,"FLEX","p1","p2","",False,NOW))

def test_opponent_surge_and_weekly_priority_adds():
    before=[OpponentProjectionSnapshot("opp","a",20,"feed",NOW)]
    after=[OpponentProjectionSnapshot("opp","a",30,"feed",NOW),OpponentProjectionSnapshot("opp","b",5,"feed",NOW)]
    assert detect_opponent_surge(before,after,as_of=NOW).counter_required
    candidates=[WaiverCandidate(str(i),"RB",True,10-i,.8,.8,.8,"pool",NOW) for i in range(7)]
    result=build_weekly_priority_adds(candidates,season=2026,week=16,as_of=NOW,top_k=5)
    assert len(result.position_rankings["RB"])==5 and len(result.blocked_candidates)==2

def test_self_diagnostics_never_exposes_configured_secret_values():
    engine=create_engine("sqlite://");Base.metadata.create_all(engine)
    cfg=SimpleNamespace(jwt_secret=SecretStr("sensitive-jwt-value"),oauth_encryption_key=SecretStr("sensitive-encryption-value"),
        yahoo_client_id=SecretStr("client-id-value"),yahoo_client_secret=SecretStr("client-secret-value"),
        yahoo_redirect_uri="https://example/callback",sportsdataio_api_key=None)
    with Session(engine) as s:
        s.add(SourceRegistryRow(provider_key="yahoo",display_name="Yahoo",source_type="api",supported_categories=[],enabled=True));s.flush()
        report=run_system_diagnostics(s,settings=cfg,now=NOW)
        assert report.status=="warning"
        assert report.checks["jwt_signing_key"]=="configured"
        assert "sensitive-jwt-value" not in str(report)
        assert "sensitive-encryption-value" not in str(report)
        assert "client-secret-value" not in str(report)
    engine.dispose()
