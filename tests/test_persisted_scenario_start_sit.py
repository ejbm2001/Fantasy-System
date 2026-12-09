from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.db.base import Base
from app.db.models import LeagueProfileRow
from app.services.persisted_scenario_start_sit import (
    PersistedScenarioStartSitInput,
    evaluate_persisted_scenario_start_sit,
)

NOW = datetime(2026, 12, 9, 17, 0, tzinfo=UTC)


@pytest.fixture
def session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        yield db
    engine.dispose()


def request(**overrides):
    values = {
        "owner_id": "tenant-a",
        "provider": "yahoo",
        "league_id": "league-1",
        "season": 2026,
        "week": 14,
        "season_type": "REG",
        "lineup_slot": "FLEX",
        "recommended_player_id": "player-a",
        "alternative_player_id": "player-b",
        "lock_at": NOW + timedelta(hours=1),
        "recommended_kickoff_at": NOW + timedelta(hours=2),
        "alternative_kickoff_at": NOW + timedelta(hours=3),
    }
    values.update(overrides)
    return PersistedScenarioStartSitInput.model_validate(values)


def add_profile(session, *, owner="tenant-a", state="partial"):
    session.add(
        LeagueProfileRow(
            owner_id=owner,
            provider="yahoo",
            provider_user_id="yahoo-user",
            provider_league_id="league-1",
            provider_team_id="team-1",
            season=2026,
            configuration={
                "scoring_format": "ppr",
                "roster_positions": {"FLEX": 1},
            },
            configuration_hash="a" * 64,
            verification_state=state,
            retrieved_at=NOW - timedelta(hours=1),
        )
    )
    session.flush()


def test_blocks_partial_league_profile_before_loading_any_candidate_data(session):
    add_profile(session, state="partial")
    with pytest.raises(ValueError, match="league truth is not verified"):
        evaluate_persisted_scenario_start_sit(session, request(), now=NOW)


def test_blocks_cross_tenant_league_lookup(session):
    add_profile(session, owner="tenant-b", state="verified")
    with pytest.raises(ValueError, match="not found in authenticated owner scope"):
        evaluate_persisted_scenario_start_sit(session, request(), now=NOW)


def test_rejects_caller_supplied_trust_flags_or_projection_values():
    with pytest.raises(ValueError, match="Extra inputs are not permitted"):
        request(recommended_projected_points=99)
    with pytest.raises(ValueError, match="Extra inputs are not permitted"):
        request(evidence_gate_passed=True)


def test_rejects_unknown_scoring_format_in_verified_profile(session):
    add_profile(session, state="verified")
    profile = session.query(LeagueProfileRow).one()
    profile.configuration = {
        "scoring_format": "unknown",
        "roster_positions": {"FLEX": 1},
    }
    with pytest.raises(ValueError, match="scoring format is unsupported"):
        evaluate_persisted_scenario_start_sit(session, request(), now=NOW)


def test_rejects_missing_explicit_scoring_format(session):
    add_profile(session, state="verified")
    profile = session.query(LeagueProfileRow).one()
    profile.configuration = {"roster_positions": {"FLEX": 1}}
    with pytest.raises(ValueError, match="lacks an explicit scoring format"):
        evaluate_persisted_scenario_start_sit(session, request(), now=NOW)
