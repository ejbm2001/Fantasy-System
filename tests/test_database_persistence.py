from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from app.db.base import Base
from app.db.models import (
    ConflictRow,
    EvidenceRow,
    LeagueProfileRow,
    NFLPlayerRow,
    PlayerCrosswalkRow,
    SourceRegistryRow,
)
from app.db.repositories import (
    get_league_profile,
    register_source,
    store_conflict,
    store_crosswalk,
    store_evidence,
    store_league_profile,
    store_nfl_player,
)
from app.services.integrity_firewall import (
    ConflictLedger,
    EvidenceCategory,
    EvidenceRecord,
    EvidenceState,
)


@pytest.fixture
def session():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        yield db
        db.rollback()
    engine.dispose()


def test_evidence_is_persisted_with_provenance(session):
    record = EvidenceRecord(
        entity_type="player",
        entity_id="nfl:123",
        category=EvidenceCategory.INJURY,
        value="questionable",
        provider="feed-a",
        provider_record_id="p-123",
        state=EvidenceState.VERIFIED,
        retrieved_at=datetime(2026, 12, 1, 12, tzinfo=UTC),
    )
    row = store_evidence(session, record)
    stored = session.scalar(select(EvidenceRow).where(EvidenceRow.id == row.id))
    assert stored is not None
    assert stored.provider == "feed-a"
    assert stored.value == "questionable"


def test_crosswalk_is_idempotent_and_rejects_collision(session):
    first = store_crosswalk(
        session, provider="Yahoo", provider_player_id="7", canonical_player_id="nfl:7"
    )
    second = store_crosswalk(
        session, provider="yahoo", provider_player_id="7", canonical_player_id="nfl:7"
    )
    assert first.id == second.id
    with pytest.raises(ValueError, match="identity collision"):
        store_crosswalk(
            session, provider="yahoo", provider_player_id="7", canonical_player_id="nfl:8"
        )
    assert session.scalar(select(func.count()).select_from(PlayerCrosswalkRow)) == 1


def test_conflict_is_persisted_for_audit(session):
    ledger = ConflictLedger()
    first = EvidenceRecord(
        entity_type="player",
        entity_id="nfl:123",
        category=EvidenceCategory.TEAM_ASSIGNMENT,
        value="KC",
        provider="feed-a",
        provider_record_id="a-1",
        state=EvidenceState.VERIFIED,
        retrieved_at=datetime(2026, 12, 1, 12, tzinfo=UTC),
    )
    second = first.model_copy(update={"value": "DEN", "provider": "feed-b"})
    ledger.add(first)
    conflict = ledger.add(second)
    assert conflict is not None
    row = store_conflict(session, conflict)
    stored = session.scalar(select(ConflictRow).where(ConflictRow.id == row.id))
    assert stored is not None
    assert stored.values == ["DEN", "KC"]
    assert stored.providers == ["feed-a", "feed-b"]


def test_source_registry_upsert_is_explicitly_disabled_by_default(session):
    source = register_source(
        session,
        provider_key="sample-feed",
        display_name="Sample Feed",
        source_type="nfl_data",
        supported_categories=["team_assignment", "injury"],
    )
    assert source.enabled is False
    assert session.scalar(select(func.count()).select_from(SourceRegistryRow)) == 1


def test_canonical_player_rejects_stale_overwrite(session):
    current = datetime(2026, 12, 1, 12, tzinfo=UTC)
    player = store_nfl_player(
        session,
        canonical_player_id="nfl:123",
        full_name="Example Player",
        position="RB",
        current_team="KC",
        roster_status="active",
        source_provider="official",
        source_record_id="r1",
        retrieved_at=current,
    )
    assert player.current_team == "KC"
    with pytest.raises(ValueError, match="stale player source"):
        store_nfl_player(
            session,
            canonical_player_id="nfl:123",
            full_name="Example Player",
            position="RB",
            current_team="DEN",
            roster_status="active",
            source_provider="old-feed",
            source_record_id="r0",
            retrieved_at=current - timedelta(hours=1),
        )
    assert session.get(NFLPlayerRow, "nfl:123").current_team == "KC"


def test_league_profile_reads_are_owner_scoped(session):
    fetched = datetime(2026, 12, 1, 12, tzinfo=UTC)
    config = {"scoring": {"pass_td": 6}, "roster": {"QB": 1}}
    first = store_league_profile(
        session,
        owner_id="owner-a",
        provider="Yahoo",
        provider_user_id="yahoo-user",
        provider_league_id="131831",
        provider_team_id="8",
        season=2026,
        configuration=config,
        verification_state="imported_unverified",
        retrieved_at=fetched,
    )
    second = store_league_profile(
        session,
        owner_id="owner-b",
        provider="Yahoo",
        provider_user_id="other-user",
        provider_league_id="131831",
        provider_team_id="2",
        season=2026,
        configuration=config,
        verification_state="imported_unverified",
        retrieved_at=fetched,
    )
    assert first.id != second.id
    assert (
        get_league_profile(
            session, owner_id="owner-a", provider="yahoo", provider_league_id="131831", season=2026
        ).provider_team_id
        == "8"
    )
    assert (
        get_league_profile(
            session, owner_id="owner-b", provider="yahoo", provider_league_id="131831", season=2026
        ).provider_team_id
        == "2"
    )
    assert (
        get_league_profile(
            session, owner_id="owner-c", provider="yahoo", provider_league_id="131831", season=2026
        )
        is None
    )
    assert session.scalar(select(func.count()).select_from(LeagueProfileRow)) == 2


def test_league_configuration_hash_is_order_independent(session):
    common = {
        "owner_id": "owner-a",
        "provider": "yahoo",
        "provider_user_id": "user",
        "provider_league_id": "league",
        "provider_team_id": "team",
        "season": 2026,
        "verification_state": "imported_unverified",
        "retrieved_at": datetime(2026, 12, 1, 12, tzinfo=UTC),
    }
    first = store_league_profile(session, configuration={"a": 1, "b": 2}, **common)
    second = store_league_profile(session, configuration={"b": 2, "a": 1}, **common)
    assert first.configuration_hash == second.configuration_hash


def test_repository_rejects_unearned_verified_league_state(session):
    with pytest.raises(ValueError, match="authenticated provider verification is not implemented"):
        store_league_profile(
            session,
            owner_id="owner-a",
            provider="yahoo",
            provider_user_id="yahoo-user",
            provider_league_id="131831",
            provider_team_id="8",
            season=2026,
            configuration={"roster": {"QB": 1}},
            verification_state="verified",
            retrieved_at=datetime(2026, 12, 1, 12, tzinfo=UTC),
        )


def test_repository_rejects_blank_provider_user_identity(session):
    with pytest.raises(ValueError, match="provider user"):
        store_league_profile(
            session,
            owner_id="owner-a",
            provider="yahoo",
            provider_user_id=" ",
            provider_league_id="131831",
            provider_team_id="8",
            season=2026,
            configuration={"roster": {"QB": 1}},
            verification_state="partial",
            retrieved_at=datetime(2026, 12, 1, 12, tzinfo=UTC),
        )


def test_league_profile_cannot_be_rebound_to_different_provider_account(session):
    retrieved_at = datetime(2026, 12, 1, 12, tzinfo=UTC)
    common = {
        "owner_id": "owner-a",
        "provider": "yahoo",
        "provider_league_id": "131831",
        "provider_team_id": "8",
        "season": 2026,
        "configuration": {"roster": {"QB": 1}},
        "verification_state": "imported_unverified",
        "retrieved_at": retrieved_at,
    }
    original = store_league_profile(session, provider_user_id="yahoo-account-a", **common)
    with pytest.raises(ValueError, match="provider account identity mismatch"):
        store_league_profile(session, provider_user_id="yahoo-account-b", **common)
    session.flush()
    stored = get_league_profile(
        session,
        owner_id="owner-a",
        provider="yahoo",
        provider_league_id="131831",
        season=2026,
    )
    assert stored.id == original.id
    assert stored.provider_user_id == "yahoo-account-a"


def test_evidence_ingestion_is_idempotent_for_same_provider_record(session):
    first = EvidenceRecord(
        entity_type="player",
        entity_id="nfl:123",
        category=EvidenceCategory.INJURY,
        value="questionable",
        provider="feed-a",
        provider_record_id="p-123",
        state=EvidenceState.VERIFIED,
        retrieved_at=datetime(2026, 12, 1, 12, tzinfo=UTC),
        payload_sha256="a" * 64,
    )
    refreshed = first.model_copy(update={"retrieved_at": datetime(2026, 12, 1, 13, tzinfo=UTC)})

    original = store_evidence(session, first)
    replay = store_evidence(session, refreshed)

    assert replay.id == original.id
    assert session.scalar(select(func.count()).select_from(EvidenceRow)) == 1
    assert replay.retrieved_at == first.retrieved_at


def test_evidence_ingestion_rejects_changed_content_for_same_provider_record(session):
    first = EvidenceRecord(
        entity_type="player",
        entity_id="nfl:123",
        category=EvidenceCategory.INJURY,
        value="questionable",
        provider="feed-a",
        provider_record_id="p-123",
        state=EvidenceState.VERIFIED,
        retrieved_at=datetime(2026, 12, 1, 12, tzinfo=UTC),
        payload_sha256="a" * 64,
    )
    store_evidence(session, first)

    with pytest.raises(ValueError, match="different content"):
        store_evidence(session, first.model_copy(update={"value": "out"}))

def test_crosswalk_recovers_identical_concurrent_insert(session, monkeypatch):
    first = store_crosswalk(
        session, provider="yahoo", provider_player_id="race-7", canonical_player_id="nfl:7"
    )
    original_scalar = session.scalar
    hide_first_lookup = True

    def scalar(statement, *args, **kwargs):
        nonlocal hide_first_lookup
        if hide_first_lookup:
            hide_first_lookup = False
            return None
        return original_scalar(statement, *args, **kwargs)

    monkeypatch.setattr(session, "scalar", scalar)
    replay = store_crosswalk(
        session, provider="yahoo", provider_player_id="race-7", canonical_player_id="nfl:7"
    )

    assert replay.id == first.id


def test_crosswalk_rejects_racing_identity_collision(session, monkeypatch):
    store_crosswalk(
        session, provider="yahoo", provider_player_id="race-8", canonical_player_id="nfl:8"
    )
    original_scalar = session.scalar
    hide_first_lookup = True

    def scalar(statement, *args, **kwargs):
        nonlocal hide_first_lookup
        if hide_first_lookup:
            hide_first_lookup = False
            return None
        return original_scalar(statement, *args, **kwargs)

    monkeypatch.setattr(session, "scalar", scalar)
    with pytest.raises(ValueError, match="identity collision"):
        store_crosswalk(
            session, provider="yahoo", provider_player_id="race-8", canonical_player_id="nfl:9"
        )

