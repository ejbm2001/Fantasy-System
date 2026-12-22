from datetime import UTC,datetime
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from app.db.base import Base
from app.db.models import LeagueProfileRow
from app.db.predictions import PredictionRow
from app.db.session import get_db_session
from app.schemas.identity import AuthenticatedUser
from app.services.auth import get_authenticated_user

def test_league_and_prediction_reads_do_not_cross_tenant():
    from app.main import app
    engine=create_engine("sqlite://",connect_args={"check_same_thread":False},poolclass=StaticPool)
    Base.metadata.create_all(engine)
    now=datetime(2026,12,22,12,tzinfo=UTC)
    with Session(engine) as session:
        profile=LeagueProfileRow(owner_id="tenant-b",provider="yahoo",provider_user_id="yb",
            provider_league_id="league-1",provider_team_id="2",season=2026,
            configuration={},configuration_hash="a"*64,verification_state="verified",retrieved_at=now)
        prediction=PredictionRow(owner_id="tenant-b",prediction_key="k",league_id="league-1",
            season=2026,week=16,season_type="REG",subject_type="player",subject_id="p",
            position="RB",prediction_type="projection",scoring_format="ppr",
            predicted_value=12,confidence=.7,model_version="test",evidence_snapshot={"source":"feed"},
            prediction_digest="b"*64,issued_at=now,lock_at=now,kickoff_at=now)
        session.add_all([profile,prediction]);session.commit()
        prediction_id=prediction.id
    def db_override():
        with Session(engine) as session: yield session
    app.dependency_overrides[get_db_session]=db_override
    app.dependency_overrides[get_authenticated_user]=lambda:AuthenticatedUser(user_id="tenant-a")
    try:
        client=TestClient(app)
        assert client.get("/v1/leagues/yahoo/league-1?season=2026").status_code==404
        assert client.get(f"/v1/predictions/{prediction_id}").status_code==404
        assert client.get("/v1/predictions?season=2026").json()["count"]==0
    finally:
        app.dependency_overrides.clear()
        engine.dispose()

def test_outcome_ingestion_requires_separate_operator_authorization(monkeypatch):
    from fastapi.testclient import TestClient
    import app.main as main_module
    from app.main import app
    from app.schemas.identity import AuthenticatedUser
    from app.services.auth import get_authenticated_user
    from app.db.session import get_db_session
    engine=create_engine("sqlite://",connect_args={"check_same_thread":False},poolclass=StaticPool)
    Base.metadata.create_all(engine)
    def db_override():
        with Session(engine) as session: yield session
    app.dependency_overrides[get_db_session]=db_override
    app.dependency_overrides[get_authenticated_user]=lambda:AuthenticatedUser(user_id="tenant-a")
    monkeypatch.setattr(main_module.settings,"dna_operations_key",None)
    try:
        response=TestClient(app).post("/v1/predictions/p1/outcomes",json={
            "actual_value":12,"actual_source":"boxscore","source_record_id":"r1",
            "retrieved_at":"2026-12-22T12:00:00Z"
        })
        assert response.status_code==503
    finally:
        app.dependency_overrides.clear()
        engine.dispose()
