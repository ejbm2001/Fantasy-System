from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.db.base import Base
from app.db.models import SourceClaimRow, SourceRegistryRow
from app.services.waiver_claim_verification import verify_waiver_candidate_claims

NOW = datetime(2026, 12, 29, 18, tzinfo=UTC)
CATEGORIES = (
    "team_assignment", "transaction", "injury", "depth_chart",
    "player_usage", "opponent_defense", "schedule",
)


@pytest.fixture
def session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        yield db
    engine.dispose()


def add_claim(session, *, record_id, player_id, category, now=NOW, metadata=None):
    session.add(SourceClaimRow(
        id=record_id,
        fingerprint=(record_id + "f" * 64)[:64],
        source_key="trusted-feed",
        publisher_name="Trusted Feed",
        publisher_url="https://example.invalid/feed",
        subject_type="player",
        subject_id=player_id,
        claim_type=category,
        evidence_class="verified_fact",
        claim_text=f"Verified {category} for {player_id}",
        published_at=now - timedelta(minutes=1),
        captured_at=now - timedelta(minutes=1),
        metadata_json=metadata or {},
    ))
    session.flush()


def make_candidate(session):
    session.add(SourceRegistryRow(
        provider_key="trusted-feed",
        display_name="Trusted Feed",
        source_type="api",
        supported_categories=[*CATEGORIES, "game_state"],
        authority_notes="Test-only verified feed",
        enabled=True,
    ))
    evidence_by_player = {}
    for player_id in ("add-player", "drop-player"):
        evidence = []
        for category in CATEGORIES:
            record_id = f"{player_id}-{category}"
            add_claim(
                session, record_id=record_id, player_id=player_id, category=category
            )
            evidence.append(SimpleNamespace(
                category=category,
                source="trusted-feed",
                source_record_id=record_id,
                retrieved_at=NOW - timedelta(minutes=1),
            ))
        evidence_by_player[player_id] = SimpleNamespace(
            player_id=player_id,
            evidence=evidence,
        )
    game_id = "add-player-game-state"
    add_claim(
        session,
        record_id=game_id,
        player_id="add-player",
        category="game_state",
        metadata={"game_state": "not_started"},
    )
    candidate = SimpleNamespace(
        decision=SimpleNamespace(
            add_player=evidence_by_player["add-player"],
            drop_player=evidence_by_player["drop-player"],
        ),
        game_state_record_id=game_id,
        game_state_source="trusted-feed",
        game_state_retrieved_at=NOW - timedelta(minutes=1),
        game_state="not_started",
    )
    return candidate


def test_registered_verified_claims_allow_candidate(session):
    candidate = make_candidate(session)
    verify_waiver_candidate_claims(session, candidate, now=NOW)


def test_unregistered_source_claim_is_rejected(session):
    candidate = make_candidate(session)
    candidate.decision.add_player.evidence[0].source_record_id = "missing-claim"
    with pytest.raises(PermissionError, match="verified source claim"):
        verify_waiver_candidate_claims(session, candidate, now=NOW)


def test_disabled_source_is_rejected(session):
    candidate = make_candidate(session)
    registry = session.scalar(select(SourceRegistryRow).where(\n        SourceRegistryRow.provider_key == "trusted-feed"\n    ))
    registry.enabled = False
    with pytest.raises(PermissionError, match="not enabled"):
        verify_waiver_candidate_claims(session, candidate, now=NOW)


def test_game_state_claim_must_match_recorded_value(session):
    candidate = make_candidate(session)
    claim = session.get(SourceClaimRow, candidate.game_state_record_id)
    claim.metadata_json = {"game_state": "in_progress"}
    with pytest.raises(PermissionError, match="game-state value"):
        verify_waiver_candidate_claims(session, candidate, now=NOW)


def test_source_claim_cannot_be_future_dated(session):
    candidate = make_candidate(session)
    claim = session.get(SourceClaimRow, candidate.game_state_record_id)
    claim.captured_at = NOW + timedelta(minutes=1)
    with pytest.raises(PermissionError, match="stale or future-dated"):
        verify_waiver_candidate_claims(session, candidate, now=NOW)
