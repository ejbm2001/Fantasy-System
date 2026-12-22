from datetime import UTC,datetime,timedelta
import pytest
from types import SimpleNamespace
from app.services.decision_engine import ScoringFormat,StartSitComparisonInput
from app.services.orchestrator import orchestrate_start_sit_comparison

def test_orchestrator_blocks_missing_gates():
    now=datetime(2026,12,22,12,tzinfo=UTC)
    projection=SimpleNamespace(player_id="p",projected_points=20,scoring_format="ppr")
    payload=StartSitComparisonInput("l","a"*64,True,now,ScoringFormat.PPR,"FLEX",projection,projection,True,True,False,now+timedelta(hours=1),now+timedelta(hours=2),now+timedelta(hours=2))
    with pytest.raises(ValueError,match="evidence gate"):
        orchestrate_start_sit_comparison(payload,now=now)
