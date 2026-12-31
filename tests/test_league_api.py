import json
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.core.config import Settings
from app.db.base import Base
from app.db.models import (
    EvidenceRow,
    LeagueProfileRow,
    LeagueRosterPlayerRow,
    PlayerCrosswalkRow,
    SourceGovernanceRow,
    SourceRegistryRow,
)
from app.db.predictions import (
    ProbabilityForecastRow,
    StartSitDecisionRow,
    WaiverDecisionRow,
)
from app.services.probability_forecasts import record_probability_forecast
from app.db.repositories import store_league_profile
from app.db.session import get_db_session
from app.main import app
from app.schemas.start_sit import StartSitDecisionCreate
from app.schemas.waiver import WaiverDecisionCreate
from app.services import auth
from app.services.prediction_ledger import record_outcome, record_prediction

SECRET = "test-only-secret-that-is-at-least-32-characters-long"


@pytest.fixture
def database_session():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        yield session
    engine.dispose()


@pytest.fixture
def client(database_session, monkeypatch):
    monkeypatch.setattr(
        auth,
        "get_settings",
        lambda: Settings(jwt_secret=SECRET, jwt_issuer="dna-auth", jwt_audience="dna-api"),
    )

    def override_session():
        yield database_session

    app.dependency_overrides[get_db_session] = override_session
    yield TestClient(app)
    app.dependency_overrides.clear()


def make_token(subject: str) -> str:
    now = datetime.now(UTC)
    return jwt.encode(
        {
            "sub": subject,
            "iss": "dna-auth",
            "aud": "dna-api",
            "iat": now,
            "exp": now + timedelta(minutes=5),
        },
        SECRET,
        algorithm="HS256",
    )


def seed_profile(session: Session, owner: str, team: str) -> None:
    store_league_profile(
        session,
        owner_id=owner,
        provider="yahoo",
        provider_user_id=f"user-{owner}",
        provider_league_id="131831",
        provider_team_id=team,
        season=2026,
        configuration={"roster": {"QB": 1}, "scoring": {"pass_td": 6}},
        verification_state="imported_unverified",
        retrieved_at=datetime(2026, 12, 1, 12, tzinfo=UTC),
    )
    session.commit()


def seed_player_decision_evidence(session: Session, player_ids: list[str]) -> None:
    categories = [
        "player_identity",
        "team_assignment",
        "injury",
        "game_status",
        "transaction",
        "depth_chart",
        "projection",
        "player_usage",
        "availability",
        "opponent",
        "opponent_defense",
    ]
    session.add(
        SourceRegistryRow(
            provider_key="trusted-test-feed",
            display_name="Trusted Test Feed",
            source_type="test",
            supported_categories=categories,
            authority_notes="Enabled test-only evidence source",
            enabled=True,
        )
    )
    retrieved_at = datetime.now(UTC)
    session.add(SourceGovernanceRow(
        provider_key="trusted-test-feed", trust_tier="primary_authorized",
        license_status="confirmed", timestamp_semantics="source_observed_at",
        supported_entity_types=["player", "team"],
        freshness_seconds={category: 86400 for category in categories},
        policy_version="test-v1", reviewed_by="test-operator",
        review_reference="test://source-approval",
        reviewed_at=retrieved_at - timedelta(days=1), active=True,
    ))
    for player_index, player_id in enumerate(player_ids):
        provider_player_id = f"provider-player-{player_index + 1}"
        session.add(
            PlayerCrosswalkRow(
                provider="trusted-test-feed",
                provider_player_id=provider_player_id,
                canonical_player_id=player_id,
            )
        )
        for index, category in enumerate(categories):
            if category == "opponent_defense":
                continue
            if category == "projection":
                value = json.dumps(
                    {
                        "player_id": player_id,
                        "season": 2026,
                        "season_type": "REG",
                        "week": 14,
                        "scoring_format": "ppr",
                        "projected_points": 18.5 if player_index == 0 else 15.0,
                        "standard_deviation": 4.0,
                        "kickoff_at": (
                            retrieved_at + timedelta(hours=2 if player_index == 0 else 5)
                        ).isoformat(),
                    }
                )
            elif category == "player_usage":
                value = json.dumps(
                    {
                        "snap_share": 0.82,
                        "route_participation": 0.91,
                        "target_share": 0.24,
                        "carries_per_game": 3.5,
                        "red_zone_touches_per_game": 1.2,
                        "role": "starter",
                        "confidence": 0.9,
                    }
                )
            elif category == "availability":
                value = json.dumps(
                    {
                        "player_status": "active",
                        "quarterback_availability": 0.95,
                        "offensive_line_availability": 0.88,
                        "key_weapon_availability": 0.9,
                        "opponent_front_seven_availability": 0.86,
                        "opponent_secondary_availability": 0.92,
                        "confidence": 0.9,
                    }
                )
            elif category == "opponent":
                value = "BUF"
            else:
                value = f"{player_id}:{category}"
            session.add(
                EvidenceRow(
                    entity_type="player",
                    entity_id=player_id,
                    category=category,
                    value=value,
                    provider="trusted-test-feed",
                    provider_record_id=(
                        f"projection:2026REG:14:{provider_player_id}"
                        if category == "projection"
                        else f"{player_id}:{index}"
                    ),
                    state="verified",
                    retrieved_at=retrieved_at,
                    observed_at=retrieved_at - timedelta(seconds=30),
                )
            )
    session.add(
        EvidenceRow(
            entity_type="team",
            entity_id="BUF",
            category="opponent_defense",
            value=json.dumps(
                {
                    "pressure_rate": 0.28,
                    "sack_rate": 0.075,
                    "rush_yards_allowed_per_carry": 4.5,
                    "te_yards_allowed_per_route": 1.35,
                    "explosive_pass_rate_allowed": 0.12,
                    "red_zone_td_rate_allowed": 0.58,
                    "confidence": 0.9,
                }
            ),
            provider="trusted-test-feed",
            provider_record_id="BUF:opponent-defense",
            state="verified",
            retrieved_at=retrieved_at,
            observed_at=retrieved_at - timedelta(seconds=30),
        )
    )
    session.flush()


def seed_league_roster_eligibility(
    session: Session,
    player_positions: dict[str, list[str]],
    *,
    owner_id: str = "alice",
    league_id: str = "131831",
    season: int = 2026,
) -> None:
    retrieved_at = datetime.now(UTC)
    for player_id, eligible_positions in player_positions.items():
        session.add(
            LeagueRosterPlayerRow(
                owner_id=owner_id,
                provider="yahoo",
                provider_user_id="yahoo-user-alice",
                provider_league_id=league_id,
                season=season,
                canonical_player_id=player_id,
                position=eligible_positions[0],
                eligible_positions=eligible_positions,
                verification_state="verified",
                source_provider="yahoo",
                source_record_id=f"roster:{player_id}",
                retrieved_at=retrieved_at,
            )
        )
    session.flush()


def test_yahoo_roster_endpoint_does_not_disclose_another_tenant(
    client, database_session, monkeypatch
):
    seed_profile(database_session, "bob", "2")

    def must_not_load(*args, **kwargs):
        pytest.fail("cross-tenant roster lookup must stop before token access")

    monkeypatch.setattr("app.main.load_oauth_tokens", must_not_load)
    response = client.get(
        "/v1/leagues/yahoo/131831/roster?game_key=470&season=2026",
        headers={"Authorization": f"Bearer {make_token('alice')}"},
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "Yahoo league profile not found"


def test_same_provider_league_id_isolated_between_tenants(client, database_session):
    # Yahoo league IDs are provider-global; ownership and team snapshots remain tenant-local.
    seed_profile(database_session, "alice", "8")
    seed_profile(database_session, "bob", "2")

    alice = client.get(
        "/v1/leagues/yahoo/131831?season=2026",
        headers={"Authorization": f"Bearer {make_token('alice')}"},
    )
    bob = client.get(
        "/v1/leagues/yahoo/131831?season=2026",
        headers={"Authorization": f"Bearer {make_token('bob')}"},
    )

    assert alice.status_code == bob.status_code == 200
    assert alice.json()["provider_team_id"] == "8"
    assert bob.json()["provider_team_id"] == "2"
    assert alice.json()["configuration_hash"] == bob.json()["configuration_hash"]


def test_league_endpoint_uses_authenticated_tenant_not_query_owner(client, database_session):
    seed_profile(database_session, "alice", "8")
    seed_profile(database_session, "bob", "2")
    response = client.get(
        "/v1/leagues/yahoo/131831?season=2026&owner_id=bob",
        headers={"Authorization": f"Bearer {make_token('alice')}"},
    )
    assert response.status_code == 200
    assert response.json()["provider_team_id"] == "8"


def test_league_endpoint_does_not_disclose_another_tenant(client, database_session):
    seed_profile(database_session, "bob", "2")
    response = client.get(
        "/v1/leagues/yahoo/131831?season=2026",
        headers={"Authorization": f"Bearer {make_token('alice')}"},
    )
    assert response.status_code == 404


def test_league_endpoint_requires_authentication(client, database_session):
    seed_profile(database_session, "alice", "8")
    response = client.get("/v1/leagues/yahoo/131831?season=2026")
    assert response.status_code == 401


def test_league_endpoint_validates_season(client):
    response = client.get(
        "/v1/leagues/yahoo/131831?season=1800",
        headers={"Authorization": f"Bearer {make_token('alice')}"},
    )
    assert response.status_code == 422


def explanation_payload(recommendation_type: str) -> dict:
    categories = {
        "player_usage",
        "opponent_defense",
        "offense_availability",
        "defense_availability",
        "league_context",
        "waiver_candidates",
        "waiver_activity",
        "schedule",
        "coaching_game_environment",
        "weather",
    }
    if recommendation_type == "start_sit":
        categories |= {"lineup_fit", "game_script"}
    else:
        categories |= {"roster_fit", "add_drop_value", "short_long_term_outlook"}

    evidence = []
    retrieved_at = datetime.now(UTC).isoformat()
    for category in sorted(categories):
        status = "projected"
        impact = "advantage"
        item = {
            "category": category,
            "finding": f"Test evidence for {category}.",
            "impact": impact,
            "status": status,
            "confidence": 0.75,
            "source": f"test-source:{category}",
            "retrieved_at": retrieved_at,
        }
        if category == "opponent_defense":
            item["impact"] = "disadvantage"
        if category == "defense_availability":
            item["impact"] = "neutral"
            item["status"] = "unknown"
        if category == "league_context":
            item["status"] = "verified"
            item["source"] = "Test league profile"
            item["retrieved_at"] = retrieved_at
        evidence.append(item)

    return {
        "recommendation_type": recommendation_type,
        "why": "The recommendation has the best supported role, matchup and roster fit.",
        "evidence": evidence,
        "alternatives": [
            {
                "label": "Next-best alternative",
                "rationale": "Lower expected opportunity but a viable fallback.",
                "advantages": ["More stable recent role"],
                "disadvantages": ["Less favorable matchup"],
            }
        ],
        "weather_relevant": True,
        "waiver_candidates_reviewed": True,
        "waiver_activity_reviewed": True,
    }


def seed_prediction(session, owner: str, key: str, actual: float) -> str:
    prediction = record_prediction(
        session,
        owner_id=owner,
        prediction_key=key,
        league_id="league-accuracy",
        season=2026,
        week=14,
        subject_type="player",
        subject_id="player-123",
        position="RB",
        prediction_type="projection",
        scoring_format="ppr",
        predicted_value=15.0,
        confidence=0.75,
        model_version="dna-test-1",
        evidence_snapshot={"usage": "verified"},
        issued_at=datetime(2026, 12, 1, 12, tzinfo=UTC),
        lock_at=datetime(2026, 12, 6, 13, tzinfo=UTC),
        kickoff_at=datetime(2026, 12, 6, 13, 5, tzinfo=UTC),
    )
    retrieved = datetime(2026, 12, 10, 12, tzinfo=UTC)
    record_outcome(
        session,
        owner_id=owner,
        prediction_id=prediction.id,
        actual_value=actual,
        actual_source="test-feed",
        source_record_id=f"test:{key}",
        retrieved_at=retrieved,
        scored_at=retrieved,
    )
    session.commit()
    return prediction.id


def test_accuracy_endpoint_is_authenticated_and_tenant_scoped(client, database_session):
    seed_prediction(database_session, "alice", "alice-projection", 20.0)
    seed_prediction(database_session, "bob", "bob-projection", 100.0)
    response = client.get(
        "/v1/accuracy/projections?season=2026&week=14&league_id=league-accuracy",
        headers={"Authorization": f"Bearer {make_token('alice')}"},
    )
    assert response.status_code == 200
    assert response.json()["owner_id"] == "alice"
    assert response.json()["count"] == 1
    assert response.json()["mae"] == 5.0


def test_prediction_list_and_detail_are_authenticated_and_tenant_scoped(
    client, database_session
):
    alice_prediction_id = seed_prediction(
        database_session, "alice", "alice-projection-ledger", 20.0
    )
    bob_prediction_id = seed_prediction(
        database_session, "bob", "bob-projection-ledger", 100.0
    )
    headers = {"Authorization": f"Bearer {make_token('alice')}"}

    listing = client.get(
        "/v1/predictions?season=2026&week=14&league_id=league-accuracy",
        headers=headers,
    )
    assert listing.status_code == 200
    assert listing.json()["count"] == 1
    assert listing.json()["predictions"][0]["prediction_id"] == alice_prediction_id
    assert listing.json()["predictions"][0]["outcome"]["actual_value"] == 20.0

    own_detail = client.get(f"/v1/predictions/{alice_prediction_id}", headers=headers)
    foreign_detail = client.get(f"/v1/predictions/{bob_prediction_id}", headers=headers)
    assert own_detail.status_code == 200
    assert own_detail.json()["prediction_id"] == alice_prediction_id
    assert foreign_detail.status_code == 404


def test_prediction_capture_uses_server_verified_projection_and_is_idempotency_guarded(
    client, database_session
):
    now = datetime.now(UTC)
    database_session.add(
        LeagueProfileRow(
            owner_id="alice",
            provider="yahoo",
            provider_user_id="yahoo-user-alice",
            provider_league_id="131831",
            provider_team_id="8",
            season=2027,
            configuration={"scoring_format": "ppr"},
            configuration_hash="c" * 64,
            verification_state="verified",
            retrieved_at=now,
        )
    )
    database_session.add(
        SourceRegistryRow(
            provider_key="trusted-test-feed",
            display_name="Trusted Test Feed",
            source_type="test",
            supported_categories=["projection"],
            authority_notes="Enabled test-only projection source",
            enabled=True,
        )
    )
    database_session.add(SourceGovernanceRow(
        provider_key="trusted-test-feed", trust_tier="primary_authorized",
        license_status="confirmed", timestamp_semantics="source_observed_at",
        supported_entity_types=["player"], freshness_seconds={"projection": 21600},
        policy_version="test-v1", reviewed_by="test-operator",
        review_reference="test://source-approval",
        reviewed_at=now - timedelta(days=1), active=True,
    ))
    database_session.add(
        PlayerCrosswalkRow(
            provider="trusted-test-feed",
            provider_player_id="provider-player-1",
            canonical_player_id="canonical-player-1",
        )
    )
    database_session.add(
        EvidenceRow(
            entity_type="player",
            entity_id="canonical-player-1",
            category="projection",
            value=json.dumps(
                {
                    "player_id": "canonical-player-1",
                    "season": 2027,
                    "week": 1,
                    "season_type": "REG",
                    "scoring_format": "ppr",
                    "projected_points": 15.5,
                    "standard_deviation": 4.0,
                    "kickoff_at": (now + timedelta(hours=2)).isoformat(),
                }
            ),
            provider="trusted-test-feed",
            provider_record_id="projection:2027REG:1:provider-player-1",
            state="verified",
            retrieved_at=now,
            observed_at=now - timedelta(seconds=30),
        )
    )
    database_session.commit()
    payload = {
        "prediction_key": "2027-week1-player1-projection",
        "provider": "yahoo",
        "league_id": "131831",
        "league_configuration_hash": "c" * 64,
        "season": 2027,
        "week": 1,
        "season_type": "REG",
        "subject_id": "canonical-player-1",
        "position": "RB",
        "scoring_format": "ppr",
        "confidence": 0.8,
        "model_version": "dna-test-1",
    }
    headers = {"Authorization": f"Bearer {make_token('alice')}"}

    response = client.post("/v1/predictions/projections", json=payload, headers=headers)
    assert response.status_code == 200
    assert response.json()["predicted_value"] == 15.5
    assert response.json()["source"] == "trusted-test-feed"
    assert response.json()["status"] == "captured_pre_kickoff"
    assert datetime.fromisoformat(response.json()["kickoff_at"].replace("Z", "+00:00")) == (now + timedelta(hours=2))
    assert response.json()["lock_at"] == response.json()["kickoff_at"]

    caller_timed = {
        **payload,
        "lock_at": (now + timedelta(hours=1)).isoformat(),
        "kickoff_at": (now + timedelta(hours=2)).isoformat(),
    }
    rejected_timing = client.post(
        "/v1/predictions/projections", json=caller_timed, headers=headers
    )
    assert rejected_timing.status_code == 422

    duplicate = client.post("/v1/predictions/projections", json=payload, headers=headers)
    assert duplicate.status_code == 409


def test_prediction_list_requires_authentication(client):
    response = client.get("/v1/predictions?season=2026")
    assert response.status_code == 401


def test_prediction_capture_rejects_unverified_league_truth(client, database_session):
    seed_profile(database_session, "alice", "8")
    profile = database_session.scalar(
        select(LeagueProfileRow).where(LeagueProfileRow.owner_id == "alice")
    )
    payload = {
        "prediction_key": "week-16-player-123-projection-v1",
        "provider": "yahoo",
        "league_id": "131831",
        "league_configuration_hash": profile.configuration_hash,
        "season": 2026,
        "week": 16,
        "season_type": "REG",
        "subject_id": "canonical-player-123",
        "position": "RB",
        "scoring_format": "ppr",
        "model_version": "dna-test-1",
    }
    response = client.post(
        "/v1/predictions/projections",
        json=payload,
        headers={"Authorization": f"Bearer {make_token('alice')}"},
    )
    assert response.status_code == 409
    assert "verified league truth" in response.json()["detail"]


def test_accuracy_endpoint_requires_authentication(client):
    response = client.get("/v1/accuracy/projections?season=2026")
    assert response.status_code == 401


def test_start_sit_capture_uses_authenticated_tenant_and_requires_pre_kickoff_context(
    client, database_session
):
    payload = {
        "decision_key": "league-131831-week14-flex-v1",
        "provider": "yahoo",
        "league_id": "131831",
        "league_configuration_hash": "b" * 64,
        "season": 2026,
        "week": 14,
        "season_type": "REG",
        "lineup_slot": "FLEX",
        "scoring_format": "ppr",
        "recommended_player_id": "canonical-player-a",
        "alternative_player_id": "canonical-player-b",
        "recommended_position": "RB",
        "alternative_position": "WR",
        "recommended_eligibility_verified": True,
        "alternative_eligibility_verified": True,
        # Deliberately false caller values prove that the server ignores them.
        "recommended_projected_points": 1.0,
        "alternative_projected_points": 100.0,
        "confidence": 0.99,
        "model_version": "caller-controlled-model",
        "roster_snapshot": {"eligible": ["canonical-player-a", "canonical-player-b"]},
        "evidence_snapshot": {"injury": "verified", "usage": "verified"},
        "explanation": explanation_payload("start_sit"),
        # Deliberately later than source truth: these request timestamps must be ignored.
        "lock_at": (datetime.now(UTC) + timedelta(hours=24)).isoformat(),
        "recommended_kickoff_at": (datetime.now(UTC) + timedelta(hours=25)).isoformat(),
        "alternative_kickoff_at": (datetime.now(UTC) + timedelta(hours=26)).isoformat(),
    }
    headers = {"Authorization": f"Bearer {make_token('alice')}"}
    blocked = client.post("/v1/decisions/start-sit", json=payload, headers=headers)
    assert blocked.status_code == 409

    database_session.add(
        LeagueProfileRow(
            owner_id="alice",
            provider="yahoo",
            provider_user_id="yahoo-user-alice",
            provider_league_id="131831",
            provider_team_id="8",
            season=2026,
            configuration={
                "roster": {"FLEX": 1},
                "scoring": {"format": "ppr"},
                "scoring_format": "ppr",
            },
            configuration_hash="b" * 64,
            verification_state="verified",
            retrieved_at=datetime.now(UTC),
        )
    )
    database_session.flush()
    missing_roster_eligibility = client.post(
        "/v1/decisions/start-sit", json=payload, headers=headers
    )
    assert missing_roster_eligibility.status_code == 409
    assert (
        "Server-verified roster eligibility"
        in missing_roster_eligibility.json()["detail"]["message"]
    )
    seed_league_roster_eligibility(
        database_session,
        {
            "canonical-player-a": ["RB", "W/R/T"],
            "canonical-player-b": ["WR", "W/R/T"],
        },
    )
    missing_evidence = client.post("/v1/decisions/start-sit", json=payload, headers=headers)
    assert missing_evidence.status_code == 409
    assert "Scenario evidence gate" in missing_evidence.json()["detail"]["message"]
    seed_player_decision_evidence(
        database_session,
        ["canonical-player-a", "canonical-player-b"],
    )
    # A current projection without source-authoritative kickoff must never fall
    # back to a caller-supplied timestamp.
    candidate_b_projection = (
        database_session.query(EvidenceRow)
        .filter_by(entity_type="player", entity_id="canonical-player-b", category="projection")
        .one()
    )
    candidate_b_payload = json.loads(candidate_b_projection.value)
    source_kickoff_b = candidate_b_payload.pop("kickoff_at")
    candidate_b_projection.value = json.dumps(candidate_b_payload)
    database_session.flush()
    missing_source_kickoff = client.post(
        "/v1/decisions/start-sit",
        json={**payload, "decision_key": "league-131831-week14-flex-missing-kickoff"},
        headers=headers,
    )
    assert missing_source_kickoff.status_code == 409
    assert "authoritative kickoff_at" in missing_source_kickoff.json()["detail"]["reason"]
    candidate_b_payload["kickoff_at"] = source_kickoff_b
    candidate_b_projection.value = json.dumps(candidate_b_payload)
    database_session.flush()

    unconfigured_slot = client.post(
        "/v1/decisions/start-sit",
        json={**payload, "decision_key": "league-131831-week14-qb", "lineup_slot": "QB"},
        headers=headers,
    )
    assert unconfigured_slot.status_code == 409
    assert "not configured" in unconfigured_slot.json()["detail"]
    response = client.post("/v1/decisions/start-sit", json=payload, headers=headers)
    assert response.status_code == 200
    assert response.json()["status"] == "captured_pre_kickoff"
    assert len(response.json()["decision_digest"]) == 64
    stored = database_session.query(StartSitDecisionRow).one()
    probability_forecast = database_session.query(ProbabilityForecastRow).one()
    assert probability_forecast.owner_id == "alice"
    assert probability_forecast.event_type == "start_sit_win"
    assert probability_forecast.subject_id == stored.id
    assert probability_forecast.probability == 0.75
    assert probability_forecast.event_definition_version == "start-sit-outscores-v1"
    assert probability_forecast.event_cutoff_at == max(
        stored.recommended_kickoff_at, stored.alternative_kickoff_at
    )
    assert stored.owner_id == "alice"
    assert stored.league_id == "131831"
    assert stored.recommended_eligibility_verified is True
    assert stored.alternative_eligibility_verified is True
    assert stored.recommended_position == "RB"
    assert stored.alternative_position == "WR"
    assert stored.recommended_player_id == "canonical-player-a"
    assert stored.alternative_player_id == "canonical-player-b"
    assert stored.recommended_projected_points == 18.5
    assert stored.alternative_projected_points == 15.0
    assert stored.confidence is None
    assert stored.model_version == "dna-start-sit-normal-v1"
    source_a = json.loads(
        database_session.query(EvidenceRow)
        .filter_by(entity_type="player", entity_id="canonical-player-a", category="projection")
        .one().value
    )["kickoff_at"]
    source_b = json.loads(
        database_session.query(EvidenceRow)
        .filter_by(entity_type="player", entity_id="canonical-player-b", category="projection")
        .one().value
    )["kickoff_at"]
    authoritative_a = datetime.fromisoformat(source_a).astimezone(UTC)
    authoritative_b = datetime.fromisoformat(source_b).astimezone(UTC)

    def as_utc(value):
        return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)

    assert as_utc(stored.recommended_kickoff_at) == authoritative_a
    assert as_utc(stored.alternative_kickoff_at) == authoritative_b
    assert as_utc(stored.lock_at) == min(authoritative_a, authoritative_b)
    assert as_utc(stored.lock_at) < datetime.now(UTC) + timedelta(hours=24)
    assert (
        stored.evidence_snapshot["server_generated_projection_comparison"]["preferred_player_id"]
        == "canonical-player-a"
    )
    scenario_result = stored.evidence_snapshot["scenario_analysis"]
    assert scenario_result["decision_type"] == "scenario_weighted_start_sit"
    assert scenario_result["preferred_player_id"] == "canonical-player-a"
    assert scenario_result["expected_recommended_points"] == 18.5
    assert scenario_result["expected_alternative_points"] == 15.0
    assert scenario_result["team_win_probability"] is None
    assert (
        stored.evidence_snapshot["scenario_analysis_status"]
        == "projection_uncertainty_scenarios_generated_uncalibrated"
    )
    assert (
        stored.evidence_snapshot["scenario_generation_assumptions"][
            "candidate_outcomes_assumed_independent"
        ]
        is True
    )
    assert stored.roster_snapshot["source"] == "authenticated_yahoo_roster"
    assert stored.evidence_snapshot["roster_eligibility"]["canonical-player-a"]["status"] == "allow"
    assert "injury" not in stored.evidence_snapshot
    assert "usage" not in stored.evidence_snapshot
    assert stored.evidence_snapshot["recommendation_explanation"]["advantages"]
    assert set(stored.evidence_snapshot["scenario_evidence"]) == {
        "canonical-player-a",
        "canonical-player-b",
    }
    assert all(
        result["status"] == "allow"
        for result in stored.evidence_snapshot["decision_safety_gate"].values()
    )
    assert set(stored.evidence_snapshot["decision_safety_gate"]) == {
        "canonical-player-a",
        "canonical-player-b",
    }
    assert stored.evidence_snapshot["recommendation_explanation"]["disadvantages_and_risks"]
    assert response.json()["explanation_report"]["decision_status"] == "ready_for_human_review"
    incomplete_payload = {
        **payload,
        "decision_key": "league-131831-week14-flex-incomplete",
        "explanation": {
            **payload["explanation"],
            "evidence": [
                item for item in payload["explanation"]["evidence"] if item["category"] != "weather"
            ],
        },
    }
    incomplete = client.post("/v1/decisions/start-sit", json=incomplete_payload, headers=headers)
    assert incomplete.status_code == 422
    assert "weather" in incomplete.json()["detail"]["missing_categories"]
    # A later caller-supplied time cannot reopen a decision after source kickoff.
    for player_id in ("canonical-player-a", "canonical-player-b"):
        projection_row = (
            database_session.query(EvidenceRow)
            .filter_by(entity_type="player", entity_id=player_id, category="projection")
            .one()
        )
        projection_payload = json.loads(projection_row.value)
        projection_payload["kickoff_at"] = (datetime.now(UTC) - timedelta(minutes=1)).isoformat()
        projection_row.value = json.dumps(projection_payload)
    database_session.flush()
    after_kickoff = client.post(
        "/v1/decisions/start-sit",
        json={**payload, "decision_key": "league-131831-week14-flex-after-kickoff"},
        headers=headers,
    )
    assert after_kickoff.status_code == 409
    assert "source-authoritative kickoff" in after_kickoff.json()["detail"]["reason"]
    assert database_session.query(StartSitDecisionRow).count() == 1


def test_start_sit_capture_requires_authentication(client):
    response = client.post("/v1/decisions/start-sit", json={})
    assert response.status_code == 401


def test_start_sit_accuracy_endpoint_requires_authentication(client):
    response = client.get("/v1/accuracy/start-sit?season=2026")
    assert response.status_code == 401


def test_waiver_decision_capture_is_authenticated_tenant_scoped_and_requires_verified_truth(
    client, database_session
):
    payload = {
        "decision_key": "league-131831-week14-add-rb-v1",
        "provider": "yahoo",
        "league_id": "131831",
        "league_configuration_hash": "c" * 64,
        "season": 2026,
        "week": 14,
        "add_player_id": "canonical-add",
        "drop_player_id": "canonical-drop",
        "waiver_priority": 1,
        "move_intent": "temporary",
        "short_term_weeks": 2,
        "model_version": "dna-waiver-test",
        "add_projected_points": 14.5,
        "drop_projected_points": 6.0,
        "roster_snapshot": {"bench": ["canonical-drop"]},
        "evidence_snapshot": {"role": "verified"},
        "explanation": explanation_payload("waiver"),
        "waiver_deadline_at": (datetime.now(UTC) + timedelta(hours=1)).isoformat(),
    }
    headers = {"Authorization": f"Bearer {make_token('alice')}"}
    blocked = client.post("/v1/decisions/waiver", json=payload, headers=headers)
    assert blocked.status_code == 409

    database_session.add(
        LeagueProfileRow(
            owner_id="alice",
            provider="yahoo",
            provider_user_id="yahoo-user-alice",
            provider_league_id="131831",
            provider_team_id="8",
            season=2026,
            configuration={"roster": {"RB": 2}, "scoring": {"format": "ppr"}},
            configuration_hash="c" * 64,
            verification_state="verified",
            retrieved_at=datetime.now(UTC),
        )
    )
    database_session.flush()
    missing_evidence = client.post("/v1/decisions/waiver", json=payload, headers=headers)
    assert missing_evidence.status_code == 409
    assert "Decision Safety Gate" in missing_evidence.json()["detail"]["message"]
    seed_player_decision_evidence(database_session, ["canonical-add", "canonical-drop"])
    response = client.post("/v1/decisions/waiver", json=payload, headers=headers)
    assert response.status_code == 200
    assert response.json()["status"] == "captured_pre_waiver_deadline"
    assert len(response.json()["decision_digest"]) == 64
    from app.db.predictions import WaiverDecisionRow

    stored = database_session.query(WaiverDecisionRow).one()
    assert stored.owner_id == "alice"
    assert stored.league_id == "131831"
    assert "role" not in stored.evidence_snapshot
    assert stored.evidence_snapshot["recommendation_explanation"]["advantages"]
    assert stored.evidence_snapshot["recommendation_explanation"]["disadvantages_and_risks"]
    assert set(stored.evidence_snapshot["decision_safety_gate"]) == {
        "canonical-add",
        "canonical-drop",
    }
    assert all(
        result["status"] == "allow"
        for result in stored.evidence_snapshot["decision_safety_gate"].values()
    )
    assert response.json()["explanation_report"]["decision_status"] == "ready_for_human_review"


def test_waiver_decision_capture_requires_authentication(client):
    response = client.post("/v1/decisions/waiver", json={})
    assert response.status_code == 401


def test_waiver_accuracy_endpoint_is_authenticated_and_tenant_scoped(client, database_session):
    response = client.get(
        "/v1/accuracy/waivers?season=2026&league_id=131831",
        headers={"Authorization": f"Bearer {make_token('alice')}"},
    )
    assert response.status_code == 200
    assert response.json()["owner_id"] == "alice"
    assert response.json()["decisions"] == 0


def test_waiver_outcome_endpoint_cannot_access_another_tenant(client, database_session):
    from app.db.predictions import WaiverDecisionRow

    decision = WaiverDecisionRow(
        owner_id="bob",
        decision_key="bob-week14",
        league_id="league-b",
        league_configuration_hash="d" * 64,
        season=2026,
        week=14,
        add_player_id="add",
        drop_player_id="drop",
        move_intent="temporary",
        short_term_weeks=1,
        model_version="test",
        add_projected_points=10,
        drop_projected_points=5,
        roster_snapshot={},
        evidence_snapshot={},
        decision_digest="e" * 64,
        issued_at=datetime(2026, 12, 1, 12, tzinfo=UTC),
        waiver_deadline_at=datetime(2026, 12, 6, 12, tzinfo=UTC),
    )
    database_session.add(decision)
    database_session.flush()
    response = client.post(
        f"/v1/decisions/waiver/{decision.id}/outcomes",
        json={
            "acquisition_status": "not_acquired",
            "acquisition_source": "yahoo",
            "acquisition_record_id": "claim",
            "horizon_weeks": 1,
            "retrieved_at": "2026-12-07T12:00:00Z",
        },
        headers={"Authorization": f"Bearer {make_token('alice')}"},
    )
    assert response.status_code == 404


def test_two_leagues_for_one_tenant_keep_settings_and_teams_separate(client, database_session):
    # These are isolated synthetic profiles, not claims about live league settings.
    return_config = {
        "roster": {"QB": 1, "RB": 2, "WR": 2, "TE": 1, "FLEX": 1, "K": 1, "DEF": 1},
        "scoring": {"format": "ppr", "pass_td": 6},
        "playoffs": {"weeks": [15, 16, 17], "bye_weeks": [15]},
    }
    house_config = {
        "roster": {"QB": 1, "RB": 2, "WR": 3, "TE": 1, "FLEX": 1, "K": 1, "DEF": 1},
        "scoring": {"format": "half_ppr", "pass_td": 4},
        "playoffs": {"weeks": [15, 16, 17], "bye_weeks": []},
    }
    retrieved = datetime(2026, 12, 1, 12, tzinfo=UTC)
    store_league_profile(
        database_session,
        owner_id="alice",
        provider="yahoo",
        provider_user_id="yahoo-user-alice",
        provider_league_id="synthetic-return-league",
        provider_team_id="8",
        season=2026,
        configuration=return_config,
        verification_state="partial",
        retrieved_at=retrieved,
    )
    store_league_profile(
        database_session,
        owner_id="alice",
        provider="yahoo",
        provider_user_id="yahoo-user-alice",
        provider_league_id="synthetic-second-league",
        provider_team_id="2",
        season=2026,
        configuration=house_config,
        verification_state="partial",
        retrieved_at=retrieved,
    )
    database_session.commit()
    headers = {"Authorization": f"Bearer {make_token('alice')}"}

    return_path = "/v1/leagues/yahoo/synthetic-return-league?season=2026"
    house_path = "/v1/leagues/yahoo/synthetic-second-league?season=2026"
    return_response = client.get(return_path, headers=headers)
    house_response = client.get(house_path, headers=headers)

    assert return_response.status_code == house_response.status_code == 200
    assert return_response.json()["provider_team_id"] == "8"
    assert house_response.json()["provider_team_id"] == "2"
    assert return_response.json()["configuration"] == return_config
    assert house_response.json()["configuration"] == house_config
    return_hash = return_response.json()["configuration_hash"]
    house_hash = house_response.json()["configuration_hash"]
    assert return_hash != house_hash


def test_waiver_add_drop_capture_is_bound_to_verified_league_and_immutable(
    client, database_session
):
    league_hash = "c" * 64
    database_session.add(
        LeagueProfileRow(
            owner_id="alice",
            provider="yahoo",
            provider_user_id="yahoo-user-alice",
            provider_league_id="synthetic-return-league",
            provider_team_id="8",
            season=2026,
            configuration={"roster": {"FLEX": 1}, "scoring": {"format": "ppr"}},
            configuration_hash=league_hash,
            verification_state="verified",
            retrieved_at=datetime.now(UTC),
        )
    )
    database_session.flush()
    seed_player_decision_evidence(
        database_session, ["canonical-waiver-add", "canonical-waiver-drop"]
    )
    deadline = (datetime.now(UTC) + timedelta(hours=2)).isoformat()
    payload = {
        "decision_key": "synthetic-return-week14-waiver",
        "provider": "yahoo",
        "league_id": "synthetic-return-league",
        "league_configuration_hash": league_hash,
        "season": 2026,
        "week": 14,
        "add_player_id": "canonical-waiver-add",
        "drop_player_id": "canonical-waiver-drop",
        "waiver_priority": 1,
        "move_intent": "temporary",
        "short_term_weeks": 2,
        "model_version": "dna-synthetic-waiver-1",
        "add_projected_points": 12.5,
        "drop_projected_points": 6.0,
        "roster_snapshot": {
            "league_id": "synthetic-return-league",
            "roster_player_ids": ["canonical-waiver-drop"],
            "add_drop_type": "temporary",
        },
        "evidence_snapshot": {"usage": "verified", "availability": "verified"},
        "explanation": explanation_payload("waiver"),
        "waiver_deadline_at": deadline,
    }
    headers = {"Authorization": f"Bearer {make_token('alice')}"}

    wrong_league_truth = client.post(
        "/v1/decisions/waiver",
        json={**payload, "league_configuration_hash": "d" * 64},
        headers=headers,
    )
    assert wrong_league_truth.status_code == 409

    response = client.post("/v1/decisions/waiver", json=payload, headers=headers)
    assert response.status_code == 200
    assert response.json()["status"] == "captured_pre_waiver_deadline"
    stored = database_session.get(WaiverDecisionRow, response.json()["decision_id"])
    assert stored is not None
    assert stored.owner_id == "alice"
    assert stored.league_id == "synthetic-return-league"
    assert stored.league_configuration_hash == league_hash
    assert stored.add_player_id == "canonical-waiver-add"
    assert stored.drop_player_id == "canonical-waiver-drop"
    assert stored.waiver_priority == 1
    assert stored.move_intent == "temporary"
    assert stored.short_term_weeks == 2
    assert stored.roster_snapshot["league_id"] == "synthetic-return-league"

    changed_replay = client.post(
        "/v1/decisions/waiver",
        json={**payload, "add_projected_points": 99.0},
        headers=headers,
    )
    assert changed_replay.status_code == 422
    assert "different immutable snapshot" in changed_replay.json()["detail"]


@pytest.mark.parametrize(
    "schema",
    [StartSitDecisionCreate, WaiverDecisionCreate],
)
def test_decision_write_schemas_reject_caller_supplied_owner_id(schema):
    # Tenant ownership must come from the verified bearer identity, never request JSON.
    with pytest.raises(ValidationError) as error:
        schema.model_validate({"owner_id": "victim"})
    assert any(
        item["loc"] == ("owner_id",) and item["type"] == "extra_forbidden"
        for item in error.value.errors()
    )


def test_weekly_results_preview_is_authenticated_tenant_scoped_and_read_only(
    client, database_session, monkeypatch
):
    calls = {}

    def fake_preview(session, **kwargs):
        calls.update(kwargs)
        return {
            "status": "preview_only",
            "owner_id": kwargs["owner_id"],
            "season": kwargs["season"],
            "week": kwargs["week"],
            "season_type": kwargs["season_type"],
            "scoring_performed": False,
            "writes_performed": 0,
        }

    monkeypatch.setattr("app.main.preview_weekly_results_refresh", fake_preview)

    unauthenticated = client.get("/v1/results/weekly/preview?season=2026&week=14")
    assert unauthenticated.status_code == 401

    response = client.get(
        "/v1/results/weekly/preview?season=2026&week=14&season_type=REG",
        headers={"Authorization": f"Bearer {make_token('alice')}"},
    )

    assert response.status_code == 200
    assert calls["owner_id"] == "alice"
    assert response.json()["owner_id"] == "alice"
    assert response.json()["status"] == "preview_only"
    assert response.json()["scoring_performed"] is False
    assert response.json()["writes_performed"] == 0


def test_weekly_results_preview_rejects_invalid_season_type(client):
    response = client.get(
        "/v1/results/weekly/preview?season=2026&week=14&season_type=PRE",
        headers={"Authorization": f"Bearer {make_token('alice')}"},
    )
    assert response.status_code == 422


def test_weekly_results_preview_maps_feed_failure_to_503(client, monkeypatch):
    from app.integrations.nflverse_results import ResultsFeedError

    def fail_preview(*args, **kwargs):
        raise ResultsFeedError("private provider detail")

    monkeypatch.setattr("app.main.preview_weekly_results_refresh", fail_preview)
    response = client.get(
        "/v1/results/weekly/preview?season=2026&week=14",
        headers={"Authorization": f"Bearer {make_token('alice')}"},
    )

    assert response.status_code == 503
    assert "no outcomes were scored" in response.json()["detail"]
    assert "private provider detail" not in response.text


def test_weekly_results_preview_maps_validation_failure_to_422(client, monkeypatch):
    def invalid_preview(*args, **kwargs):
        raise ValueError("unsupported results scope")

    monkeypatch.setattr("app.main.preview_weekly_results_refresh", invalid_preview)
    response = client.get(
        "/v1/results/weekly/preview?season=2026&week=14",
        headers={"Authorization": f"Bearer {make_token('alice')}"},
    )

    assert response.status_code == 422
    assert response.json()["detail"] == "unsupported results scope"


def test_prediction_calibration_endpoint_is_authenticated_and_tenant_scoped(
    client, database_session
):
    seed_prediction(database_session, "alice", "alice-calibration", 20.0)
    seed_prediction(database_session, "bob", "bob-calibration", 100.0)

    unauthorized = client.get("/v1/accuracy/prediction-calibration?season=2026")
    assert unauthorized.status_code == 401

    response = client.get(
        "/v1/accuracy/prediction-calibration?season=2026&week=14&league_id=league-accuracy",
        headers={"Authorization": f"Bearer {make_token('alice')}"},
    )
    assert response.status_code == 200
    report = response.json()
    assert report["owner_id"] == "alice"
    assert report["source"] == "durable_prediction_ledger"
    assert report["forecast_count"] == 1
    assert report["resolved_count"] == 1
    assert report["numeric_metrics"]["mae"] == 5.0
    assert report["calibration_status"] == "diagnostic_only"
    assert report["probability_calibration_status"] == (
        "not_available_no_stored_event_probabilities"
    )



def test_probability_calibration_endpoint_requires_authentication(client):
    response = client.get("/v1/accuracy/probability-calibration?event_type=matchup_win")
    assert response.status_code == 401


def test_probability_calibration_endpoint_is_tenant_scoped(client, database_session):
    issued = datetime(2026, 12, 16, 12, tzinfo=UTC)
    lock = datetime(2026, 12, 17, 12, tzinfo=UTC)
    cutoff = datetime(2026, 12, 17, 20, tzinfo=UTC)
    for owner, key, probability in (
        ("alice", "alice-win", 0.7),
        ("bob", "bob-win", 0.99),
    ):
        record_probability_forecast(
            database_session,
            owner_id=owner,
            forecast_key=key,
            event_type="matchup_win",
            event_definition_version="v1",
            event_description="Team wins its fantasy matchup",
            subject_type="fantasy_team",
            subject_id=f"team-{owner}",
            probability=probability,
            model_version="dna-win-v1",
            evidence_snapshot={"source": "test"},
            issued_at=issued,
            lock_at=lock,
            event_cutoff_at=cutoff,
            league_id="league-1",
            season=2026,
            week=15,
            season_type="REG",
        )
    database_session.commit()

    response = client.get(
        "/v1/accuracy/probability-calibration?event_type=matchup_win",
        headers={"Authorization": f"Bearer {make_token('alice')}"},
    )

    assert response.status_code == 200
    report = response.json()
    assert report["forecast_count"] == 1
    assert report["resolved_count"] == 0
    assert report["calibration_status"] == "diagnostic_only"


def test_probability_calibration_endpoint_requires_supported_event_type(client):
    response = client.get(
        "/v1/accuracy/probability-calibration?event_type=not-an-event",
        headers={"Authorization": f"Bearer {make_token('alice')}"},
    )
    assert response.status_code == 422



@pytest.mark.parametrize(
    ("endpoint", "payload", "decision_model"),
    [
        (
            "/v1/decisions/start-sit",
            {
                "decision_key": "cross-tenant-start-sit",
                "provider": "yahoo",
                "league_id": "131831",
                "league_configuration_hash": "f" * 64,
                "season": 2026,
                "week": 16,
                "lineup_slot": "FLEX",
                "scoring_format": "ppr",
                "recommended_player_id": "bob-player-a",
                "alternative_player_id": "bob-player-b",
                "recommended_eligibility_verified": True,
                "alternative_eligibility_verified": True,
                "recommended_projected_points": 20.0,
                "alternative_projected_points": 10.0,
                "model_version": "cross-tenant-test",
                "roster_snapshot": {},
                "evidence_snapshot": {},
                "explanation": explanation_payload("start_sit"),
                "lock_at": (datetime.now(UTC) + timedelta(hours=3)).isoformat(),
                "recommended_kickoff_at": (datetime.now(UTC) + timedelta(hours=4)).isoformat(),
                "alternative_kickoff_at": (datetime.now(UTC) + timedelta(hours=4)).isoformat(),
            },
            StartSitDecisionRow,
        ),
        (
            "/v1/decisions/waiver",
            {
                "decision_key": "cross-tenant-waiver",
                "provider": "yahoo",
                "league_id": "131831",
                "league_configuration_hash": "f" * 64,
                "season": 2026,
                "week": 16,
                "add_player_id": "bob-waiver-add",
                "drop_player_id": "bob-waiver-drop",
                "move_intent": "temporary",
                "short_term_weeks": 1,
                "model_version": "cross-tenant-test",
                "add_projected_points": 12.0,
                "drop_projected_points": 4.0,
                "roster_snapshot": {},
                "evidence_snapshot": {},
                "explanation": explanation_payload("waiver"),
                "waiver_deadline_at": (datetime.now(UTC) + timedelta(hours=2)).isoformat(),
            },
            WaiverDecisionRow,
        ),
    ],
)
def test_decision_capture_cannot_use_another_tenants_same_yahoo_league(
    client, database_session, endpoint, payload, decision_model
):
    # Bob owns this Yahoo league. Alice presents the identical provider league ID;
    # the authenticated owner scope must prevent her from borrowing Bob's truth.
    database_session.add(
        LeagueProfileRow(
            owner_id="bob",
            provider="yahoo",
            provider_user_id="yahoo-user-bob",
            provider_league_id="131831",
            provider_team_id="8",
            season=2026,
            configuration={
                "roster": {"FLEX": 1},
                "scoring": {"format": "ppr"},
                "scoring_format": "ppr",
            },
            configuration_hash="f" * 64,
            verification_state="verified",
            retrieved_at=datetime.now(UTC),
        )
    )
    database_session.commit()

    response = client.post(
        endpoint,
        json=payload,
        headers={"Authorization": f"Bearer {make_token('alice')}"},
    )

    assert response.status_code == 409
    assert "verified league truth profile" in response.text
    assert database_session.query(decision_model).count() == 0
