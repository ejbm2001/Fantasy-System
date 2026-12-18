import json
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.db.base import Base
from app.db.models import EvidenceRow, NFLPlayerRow
from app.db.repositories import register_source
from app.services.integrity_firewall import EvidenceCategory, EvidenceState
from app.services.nfl_ingestion import (
    NFLClaim,
    NFLTeamClaim,
    ingest_nfl_availability,
    ingest_nfl_claim,
    ingest_nfl_team_claim,
    ingest_nfl_transaction,
)
from app.services.scenario_evidence import (
    load_candidate_evidence,
    load_candidate_evidence_for_player,
)

NOW = datetime(2026, 12, 1, 12, tzinfo=UTC)


@pytest.fixture
def session():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add(
            NFLPlayerRow(
                canonical_player_id="nfl:player:1",
                full_name="Test Player",
                position="WR",
                current_team="KC",
                roster_status="active",
                source_provider="seed",
                source_record_id="seed-1",
                retrieved_at=NOW,
            )
        )
        db.flush()
        yield db
    engine.dispose()


def add_source(session, *, enabled=False, categories=None):
    register_source(
        session,
        provider_key="trusted-feed",
        display_name="Test feed",
        source_type="test",
        supported_categories=categories or ["injury", "transaction"],
        enabled=enabled,
    )
    session.flush()


def claim(category=EvidenceCategory.INJURY, value="questionable", **overrides):
    data = {
        "canonical_player_id": "nfl:player:1",
        "category": category,
        "value": value,
        "provider_record_id": "feed-record-1",
        "state": EvidenceState.VERIFIED,
        "retrieved_at": NOW,
    }
    data.update(overrides)
    return NFLClaim(**data)


@pytest.mark.parametrize(
    ("category", "value"),
    [
        (EvidenceCategory.PLAYER_IDENTITY, "Test Player"),
        (EvidenceCategory.TEAM_ASSIGNMENT, "NYJ"),
        (EvidenceCategory.INJURY, "questionable"),
        (EvidenceCategory.GAME_STATUS, "active"),
        (EvidenceCategory.TRANSACTION, "completed"),
        (EvidenceCategory.DEPTH_CHART, "starter"),
        (
            EvidenceCategory.PROJECTION,
            json.dumps(
                {
                    "player_id": "nfl:player:1",
                    "season": 2026,
                    "season_type": "REG",
                    "week": 14,
                    "scoring_format": "ppr",
                    "projected_points": 12.5,
                    "standard_deviation": 4.0,
                }
            ),
        ),
        (EvidenceCategory.OPPONENT, "BUF"),
    ],
)
def test_all_required_player_evidence_categories_are_validated_and_persisted(
    session, category, value
):
    add_source(session, enabled=True, categories=[category.value])
    row = ingest_nfl_claim(
        session,
        source_key="trusted-feed",
        claim=claim(
            category=category,
            value=value,
            provider_record_id=(
                "projection:2026REG:14:provider-123"
                if category == EvidenceCategory.PROJECTION
                else f"record-{category.value}"
            ),
        ),
        now=NOW,
    )
    assert row.category == category.value
    assert row.state == EvidenceState.VERIFIED.value


@pytest.mark.parametrize(
    ("category", "value"),
    [
        (EvidenceCategory.TEAM_ASSIGNMENT, "NOT_A_TEAM"),
        (EvidenceCategory.DEPTH_CHART, "maybe_starter"),
        (EvidenceCategory.PROJECTION, "NaN"),
        (EvidenceCategory.PROJECTION, "-1"),
        (EvidenceCategory.PLAYER_IDENTITY, "Different Player"),
        (EvidenceCategory.OPPONENT, "NOT_A_TEAM"),
    ],
)
def test_invalid_category_specific_values_are_rejected(session, category, value):
    add_source(session, enabled=True, categories=[category.value])
    with pytest.raises(ValueError):
        ingest_nfl_claim(
            session,
            source_key="trusted-feed",
            claim=claim(category=category, value=value),
            now=NOW,
        )


def test_disabled_source_cannot_ingest(session):
    add_source(session)
    with pytest.raises(PermissionError, match="not enabled"):
        ingest_nfl_claim(session, source_key="trusted-feed", claim=claim(), now=NOW)


def test_source_must_be_authorized_for_category(session):
    add_source(session, enabled=True, categories=["transaction"])
    with pytest.raises(PermissionError, match="not authorized"):
        ingest_nfl_claim(session, source_key="trusted-feed", claim=claim(), now=NOW)


def test_ingestion_normalizes_availability_and_persists_provenance(session):
    add_source(session, enabled=True)
    row = ingest_nfl_claim(
        session, source_key="trusted-feed", claim=claim(value="Questionable"), now=NOW
    )
    assert row.entity_id == "nfl:player:1"
    assert row.value == "questionable"
    assert row.provider == "trusted-feed"
    assert row.state == "verified"


def test_ingestion_rejects_unknown_player_and_invalid_status(session):
    add_source(session, enabled=True)
    with pytest.raises(ValueError, match="unknown canonical"):
        ingest_nfl_claim(
            session,
            source_key="trusted-feed",
            claim=claim(canonical_player_id="nfl:missing"),
            now=NOW,
        )
    with pytest.raises(ValueError):
        ingest_nfl_claim(session, source_key="trusted-feed", claim=claim(value="maybe"), now=NOW)


def test_stale_and_future_claims_are_rejected(session):
    add_source(session, enabled=True)
    with pytest.raises(ValueError, match="stale"):
        ingest_nfl_claim(
            session,
            source_key="trusted-feed",
            claim=claim(retrieved_at=NOW - timedelta(hours=5)),
            now=NOW,
        )
    with pytest.raises(ValueError, match="future"):
        ingest_nfl_claim(
            session,
            source_key="trusted-feed",
            claim=claim(retrieved_at=NOW + timedelta(minutes=1)),
            now=NOW,
        )


def test_verified_cross_provider_disagreement_is_persisted(session):
    add_source(session, enabled=True)
    ingest_nfl_claim(session, source_key="trusted-feed", claim=claim(), now=NOW)
    register_source(
        session,
        provider_key="second-feed",
        display_name="Second feed",
        source_type="test",
        supported_categories=["injury"],
        enabled=True,
    )
    second = claim(value="out", provider_record_id="second-record")
    row = ingest_nfl_claim(session, source_key="second-feed", claim=second, now=NOW)
    assert row.value == "out"
    from app.db.models import ConflictRow

    conflicts = session.query(ConflictRow).all()
    assert len(conflicts) == 1
    assert conflicts[0].values == ["out", "questionable"]


def test_exact_provider_record_replay_is_idempotent(session):
    add_source(session, enabled=True)
    first = ingest_nfl_claim(session, source_key="trusted-feed", claim=claim(), now=NOW)
    replay = ingest_nfl_claim(session, source_key="trusted-feed", claim=claim(), now=NOW)
    assert replay.id == first.id
    assert session.query(EvidenceRow).count() == 1


def test_projection_replay_is_idempotent_when_retrieved_again_later(session):
    add_source(session, enabled=True, categories=[EvidenceCategory.PROJECTION])
    projection_value = json.dumps(
        {
            "player_id": "nfl:player:1",
            "season": 2026,
            "season_type": "REG",
            "week": 14,
            "scoring_format": "ppr",
            "projected_points": 12.5,
            "standard_deviation": 4.0,
            "published_at": NOW.isoformat(),
        }
    )
    first = ingest_nfl_claim(
        session,
        source_key="trusted-feed",
        claim=claim(
            category=EvidenceCategory.PROJECTION,
            value=projection_value,
            provider_record_id="projection:2026REG:14:provider-123",
            retrieved_at=NOW,
        ),
        now=NOW,
    )
    later_retrieval = NOW + timedelta(minutes=5)
    replay = ingest_nfl_claim(
        session,
        source_key="trusted-feed",
        claim=claim(
            category=EvidenceCategory.PROJECTION,
            value=projection_value,
            provider_record_id="projection:2026REG:14:provider-123",
            retrieved_at=later_retrieval,
        ),
        now=later_retrieval,
    )

    assert replay.id == first.id
    assert session.query(EvidenceRow).count() == 1


def test_provider_record_id_reuse_with_changed_content_is_rejected(session):
    add_source(session, enabled=True)
    ingest_nfl_claim(session, source_key="trusted-feed", claim=claim(), now=NOW)
    changed = claim(value="out")
    with pytest.raises(ValueError, match="reused with different"):
        ingest_nfl_claim(session, source_key="trusted-feed", claim=changed, now=NOW)


def test_structured_usage_and_availability_claims_are_normalized_and_persisted(session):
    add_source(
        session,
        enabled=True,
        categories=["player_usage", "availability"],
    )
    usage = {
        "snap_share": 0.82,
        "route_participation": 0.91,
        "target_share": 0.24,
        "carries_per_game": 3.5,
        "red_zone_touches_per_game": 1.2,
        "role": "starter",
        "confidence": 0.9,
    }
    availability = {
        "player_status": "active",
        "quarterback_availability": 0.95,
        "offensive_line_availability": 0.88,
        "key_weapon_availability": 0.9,
        "opponent_front_seven_availability": 0.86,
        "opponent_secondary_availability": 0.92,
        "confidence": 0.9,
    }
    usage_row = ingest_nfl_claim(
        session,
        source_key="trusted-feed",
        claim=claim(
            category=EvidenceCategory.PLAYER_USAGE,
            value=json.dumps(usage),
            provider_record_id="usage-1",
        ),
        now=NOW,
    )
    availability_row = ingest_nfl_claim(
        session,
        source_key="trusted-feed",
        claim=claim(
            category=EvidenceCategory.AVAILABILITY,
            value=json.dumps(availability),
            provider_record_id="availability-1",
        ),
        now=NOW,
    )

    assert usage_row.entity_type == "player"
    assert json.loads(usage_row.value)["route_participation"] == 0.91
    assert availability_row.entity_type == "player"
    assert json.loads(availability_row.value)["offensive_line_availability"] == 0.88


def test_structured_opponent_defense_claim_is_stored_as_team_evidence(session):
    add_source(session, enabled=True, categories=["opponent_defense"])
    payload = {
        "pressure_rate": 0.28,
        "sack_rate": 0.075,
        "rush_yards_allowed_per_carry": 4.5,
        "te_yards_allowed_per_route": 1.35,
        "explosive_pass_rate_allowed": 0.12,
        "red_zone_td_rate_allowed": 0.58,
        "confidence": 0.9,
    }
    row = ingest_nfl_team_claim(
        session,
        source_key="trusted-feed",
        claim=NFLTeamClaim(
            team="buf",
            category=EvidenceCategory.OPPONENT_DEFENSE,
            value=json.dumps(payload),
            provider_record_id="opponent-buf-1",
            state=EvidenceState.VERIFIED,
            retrieved_at=NOW,
        ),
        now=NOW,
    )

    assert row.entity_type == "team"
    assert row.entity_id == "BUF"
    assert row.category == EvidenceCategory.OPPONENT_DEFENSE.value
    assert json.loads(row.value)["pressure_rate"] == 0.28


def test_scenario_evidence_loader_uses_only_verified_persisted_player_and_team_claims(session):
    add_source(
        session,
        enabled=True,
        categories=["player_usage", "availability", "opponent", "opponent_defense"],
    )
    usage = {
        "snap_share": 0.82,
        "route_participation": 0.91,
        "target_share": 0.24,
        "carries_per_game": 3.5,
        "red_zone_touches_per_game": 1.2,
        "role": "starter",
        "confidence": 0.9,
    }
    availability = {
        "player_status": "active",
        "quarterback_availability": 0.95,
        "offensive_line_availability": 0.88,
        "key_weapon_availability": 0.9,
        "opponent_front_seven_availability": 0.86,
        "opponent_secondary_availability": 0.92,
        "confidence": 0.9,
    }
    opponent = {
        "pressure_rate": 0.28,
        "sack_rate": 0.075,
        "rush_yards_allowed_per_carry": 4.5,
        "te_yards_allowed_per_route": 1.35,
        "explosive_pass_rate_allowed": 0.12,
        "red_zone_td_rate_allowed": 0.58,
        "confidence": 0.9,
    }
    ingest_nfl_claim(
        session,
        source_key="trusted-feed",
        claim=claim(
            category=EvidenceCategory.PLAYER_USAGE,
            value=json.dumps(usage),
            provider_record_id="usage-loader-1",
        ),
        now=NOW,
    )
    ingest_nfl_claim(
        session,
        source_key="trusted-feed",
        claim=claim(
            category=EvidenceCategory.AVAILABILITY,
            value=json.dumps(availability),
            provider_record_id="availability-loader-1",
        ),
        now=NOW,
    )
    ingest_nfl_claim(
        session,
        source_key="trusted-feed",
        claim=claim(
            category=EvidenceCategory.OPPONENT,
            value="BUF",
            provider_record_id="player-opponent-loader-1",
        ),
        now=NOW,
    )
    ingest_nfl_team_claim(
        session,
        source_key="trusted-feed",
        claim=NFLTeamClaim(
            team="BUF",
            category=EvidenceCategory.OPPONENT_DEFENSE,
            value=json.dumps(opponent),
            provider_record_id="opponent-loader-1",
            state=EvidenceState.VERIFIED,
            retrieved_at=NOW,
        ),
        now=NOW,
    )

    loaded = load_candidate_evidence(
        session, player_id="nfl:player:1", opponent_team="buf", now=NOW
    )
    loaded_from_schedule = load_candidate_evidence_for_player(
        session, player_id="nfl:player:1", now=NOW
    )

    assert loaded_from_schedule.opponent_team == "BUF"
    assert loaded.player_id == "nfl:player:1"
    assert loaded.opponent_team == "BUF"
    assert loaded.usage.route_participation == 0.91
    assert loaded.availability.offensive_line_availability == 0.88
    assert loaded.opponent.pressure_rate == 0.28
    with pytest.raises(ValueError, match="does not match verified persisted schedule"):
        load_candidate_evidence(session, player_id="nfl:player:1", opponent_team="KC", now=NOW)


def test_scenario_evidence_loader_blocks_missing_usage_or_opponent_data(session):
    add_source(session, enabled=True, categories=["player_usage", "availability", "opponent"])
    usage = {
        "snap_share": 0.82,
        "route_participation": 0.91,
        "target_share": 0.24,
        "carries_per_game": 3.5,
        "red_zone_touches_per_game": 1.2,
        "role": "starter",
        "confidence": 0.9,
    }
    availability = {
        "player_status": "active",
        "quarterback_availability": 0.95,
        "offensive_line_availability": 0.88,
        "key_weapon_availability": 0.9,
        "opponent_front_seven_availability": 0.86,
        "opponent_secondary_availability": 0.92,
        "confidence": 0.9,
    }
    ingest_nfl_claim(
        session,
        source_key="trusted-feed",
        claim=claim(category=EvidenceCategory.PLAYER_USAGE, value=json.dumps(usage)),
        now=NOW,
    )
    ingest_nfl_claim(
        session,
        source_key="trusted-feed",
        claim=claim(
            category=EvidenceCategory.AVAILABILITY,
            value=json.dumps(availability),
            provider_record_id="availability-missing-opponent",
        ),
        now=NOW,
    )
    ingest_nfl_claim(
        session,
        source_key="trusted-feed",
        claim=claim(
            category=EvidenceCategory.OPPONENT,
            value="BUF",
            provider_record_id="player-opponent-missing-defense",
        ),
        now=NOW,
    )

    with pytest.raises(ValueError, match="opponent_defense"):
        load_candidate_evidence(session, player_id="nfl:player:1", opponent_team="BUF", now=NOW)

def test_structured_injury_snapshot_ingests_with_provenance(session):
    from app.services.nfl_provider_contract import NormalizedNFLAvailability

    add_source(session, enabled=True, categories=["injury"])
    evidence = NormalizedNFLAvailability.model_validate(
        {
            "canonical_player_id": "nfl:player:1",
            "provider_record_id": "injury-snapshot-1",
            "status": "questionable",
            "injury_type": "hamstring",
            "body_part": "left leg",
            "practice_status": "LIMITED",
            "published_at": NOW - timedelta(minutes=20),
            "retrieved_at": NOW,
            "expected_return_at": NOW + timedelta(days=7),
        }
    )
    row = ingest_nfl_availability(
        session, source_key="trusted-feed", availability=evidence, now=NOW
    )
    payload = json.loads(row.value)
    assert row.category == EvidenceCategory.INJURY.value
    assert row.state == EvidenceState.INFERRED.value
    assert payload["status"] == "questionable"
    assert payload["practice_status"] == "LIMITED"
    assert payload["injury_type"] == "hamstring"


def test_structured_transaction_ingests_reported_event_as_inferred_evidence(session):
    from app.services.nfl_provider_contract import NormalizedNFLTransaction

    add_source(session, enabled=True, categories=["transaction"])
    event = NormalizedNFLTransaction.model_validate(
        {
            "canonical_player_id": "nfl:player:1",
            "provider_record_id": "transaction-reported-1",
            "transaction_type": "signed",
            "state": "reported",
            "team_to": "PIT",
            "occurred_at": NOW - timedelta(hours=2),
            "published_at": NOW - timedelta(hours=1),
            "retrieved_at": NOW,
        }
    )
    row = ingest_nfl_transaction(
        session, source_key="trusted-feed", transaction=event, now=NOW
    )
    payload = json.loads(row.value)
    assert row.category == EvidenceCategory.TRANSACTION.value
    assert row.state == EvidenceState.INFERRED.value
    assert payload["state"] == "reported"
    assert payload["team_to"] == "PIT"


def test_structured_ingestion_rejects_unknown_canonical_player(session):
    from app.services.nfl_provider_contract import NormalizedNFLAvailability

    add_source(session, enabled=True, categories=["injury"])
    evidence = NormalizedNFLAvailability.model_validate(
        {
            "canonical_player_id": "nfl:player:missing",
            "provider_record_id": "injury-missing-player",
            "status": "out",
            "published_at": NOW - timedelta(minutes=10),
            "retrieved_at": NOW,
        }
    )
    with pytest.raises(ValueError, match="unknown canonical"):
        ingest_nfl_availability(
            session, source_key="trusted-feed", availability=evidence, now=NOW
        )

def test_structured_injury_claim_rejects_provider_record_identity_mismatch(session):
    from app.services.nfl_provider_contract import NormalizedNFLAvailability

    add_source(session, enabled=True, categories=["injury"])
    evidence = NormalizedNFLAvailability.model_validate(
        {
            "canonical_player_id": "nfl:player:1",
            "provider_record_id": "injury-record-inside-payload",
            "status": "questionable",
            "published_at": NOW - timedelta(minutes=5),
            "retrieved_at": NOW,
        }
    )
    with pytest.raises(ValueError, match="identity or retrieval metadata"):
        ingest_nfl_claim(
            session,
            source_key="trusted-feed",
            claim=claim(
                category=EvidenceCategory.INJURY,
                value=json.dumps(evidence.model_dump(mode="json")),
                provider_record_id="different-outer-record-id",
            ),
            now=NOW,
        )



def test_provider_injury_snapshot_cannot_be_marked_verified(session):
    from app.services.nfl_provider_contract import NormalizedNFLAvailability

    add_source(session, enabled=True, categories=["injury"])
    evidence = NormalizedNFLAvailability.model_validate(
        {
            "canonical_player_id": "nfl:player:1",
            "provider_record_id": "injury-provider-verified-attempt",
            "status": "questionable",
            "published_at": NOW - timedelta(minutes=5),
            "retrieved_at": NOW,
        }
    )
    with pytest.raises(PermissionError, match="cannot be promoted to verified"):
        ingest_nfl_availability(
            session,
            source_key="trusted-feed",
            availability=evidence,
            state=EvidenceState.VERIFIED,
            now=NOW,
        )


def test_provider_transaction_event_cannot_be_marked_verified(session):
    from app.services.nfl_provider_contract import NormalizedNFLTransaction

    add_source(session, enabled=True, categories=["transaction"])
    event = NormalizedNFLTransaction.model_validate(
        {
            "canonical_player_id": "nfl:player:1",
            "provider_record_id": "transaction-provider-verified-attempt",
            "transaction_type": "signed",
            "state": "completed",
            "team_to": "PIT",
            "occurred_at": NOW - timedelta(hours=2),
            "published_at": NOW - timedelta(hours=1),
            "retrieved_at": NOW,
        }
    )
    with pytest.raises(PermissionError, match="cannot be promoted to verified"):
        ingest_nfl_transaction(
            session,
            source_key="trusted-feed",
            transaction=event,
            state=EvidenceState.VERIFIED,
            now=NOW,
        )


def test_structured_transaction_claim_rejects_provider_record_identity_mismatch(session):
    from app.services.nfl_provider_contract import NormalizedNFLTransaction

    add_source(session, enabled=True, categories=["transaction"])
    event = NormalizedNFLTransaction.model_validate(
        {
            "canonical_player_id": "nfl:player:1",
            "provider_record_id": "transaction-record-inside-payload",
            "transaction_type": "signed",
            "state": "reported",
            "team_to": "PIT",
            "occurred_at": NOW - timedelta(hours=2),
            "published_at": NOW - timedelta(hours=1),
            "retrieved_at": NOW,
        }
    )
    with pytest.raises(ValueError, match="identity or retrieval metadata"):
        ingest_nfl_claim(
            session,
            source_key="trusted-feed",
            claim=claim(
                category=EvidenceCategory.TRANSACTION,
                value=json.dumps(event.model_dump(mode="json")),
                provider_record_id="different-outer-transaction-id",
                state=EvidenceState.INFERRED,
            ),
            now=NOW,
        )
