from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.db.base import Base
from app.db.models import (
    LeagueProfileRow,
    SourceClaimRow,
    SourceRegistryRow,
    YahooTeamRosterPlayerRow,
    YahooTeamRosterSnapshotRow,
)
from app.services.authenticated_matchup_snapshot import (
    build_authenticated_yahoo_matchup_snapshot,
    build_matchup_decision_request,
)

NOW = datetime(2026, 12, 29, 18, tzinfo=UTC)


@pytest.fixture
def session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        yield db
    engine.dispose()


def add_claim(session, *, claim_id, subject_type, subject_id, claim_type, metadata, captured_at):
    session.add(SourceClaimRow(
        id=claim_id,
        fingerprint=(claim_id + "x" * 64)[:64],
        source_key="verified-provider",
        publisher_name="Verified Provider",
        publisher_url="https://example.invalid/source",
        subject_type=subject_type,
        subject_id=subject_id,
        claim_type=claim_type,
        evidence_class="verified_fact",
        claim_text=f"Verified {claim_type}",
        published_at=captured_at,
        captured_at=captured_at,
        metadata_json=metadata,
    ))
    session.flush()


def setup_matchup(session):
    session.add_all([
        SourceRegistryRow(
            provider_key="verified-provider",
            display_name="Verified Provider",
            source_type="api",
            supported_categories=["matchup_schedule", "player_status"],
            authority_notes="Test verified source",
            enabled=True,
        ),
        LeagueProfileRow(
            owner_id="owner-1",
            provider="yahoo",
            provider_user_id="yahoo-user-1",
            provider_league_id="123",
            provider_team_id="8",
            season=2026,
            configuration={
                "_dna": {
                    "verification_source": "authenticated_yahoo_oauth_import",
                    "provider_user_id": "yahoo-user-1",
                    "league_key": "470.l.123",
                    "team_key": "470.l.123.t.8",
                },
                "roster": {"QB": 1, "WR": 1},
                "scoring_format": "standard",
            },
            configuration_hash="a" * 64,
            verification_state="verified",
            retrieved_at=NOW - timedelta(hours=1),
        ),
    ])
    schedule_subject = "123:8:2026:w16"
    add_claim(
        session,
        claim_id="schedule-claim",
        subject_type="league_matchup",
        subject_id=schedule_subject,
        claim_type="matchup_schedule",
        metadata={
            "league_id": "123",
            "team_id": "8",
            "season": 2026,
            "week": 16,
            "opponent_team_id": "9",
            "lineup_lock_at": (NOW + timedelta(hours=1)).isoformat(),
            "event_cutoff_at": (NOW + timedelta(hours=4)).isoformat(),
        },
        captured_at=NOW - timedelta(minutes=5),
    )
    for team_id, team_key, players in (
        ("8", "470.l.123.t.8", [("p1", "QB"), ("p2", "WR")]),
        ("9", "470.l.123.t.9", [("o1", "QB"), ("o2", "WR")]),
    ):
        snapshot = YahooTeamRosterSnapshotRow(
            owner_id="owner-1",
            provider="yahoo",
            provider_user_id="yahoo-user-1",
            provider_league_id="123",
            season=2026,
            week=16,
            provider_team_id=team_id,
            provider_team_key=team_key,
            source_provider="yahoo",
            source_record_id=f"yahoo:authenticated:{team_id}",
            retrieved_at=NOW - timedelta(minutes=3),
            completeness_state="authenticated_verified",
            player_count=2,
        )
        session.add(snapshot)
        session.flush()
        for player_id, position in players:
            session.add(YahooTeamRosterPlayerRow(
                snapshot_id=snapshot.id,
                provider_player_id=f"yahoo-{player_id}",
                canonical_player_id=player_id,
                position=position,
                eligible_positions=[position],
                eligibility_state="verified",
            ))
    for player_id in ("p1", "o1"):
        add_claim(
            session,
            claim_id=f"status-{player_id}",
            subject_type="player",
            subject_id=player_id,
            claim_type="player_status",
            metadata={"status": "active"},
            captured_at=NOW - timedelta(minutes=2),
        )
    session.flush()


def test_builder_constructs_provider_verified_exact_matchup_snapshot(session):
    setup_matchup(session)
    snapshot, opponent_id = build_authenticated_yahoo_matchup_snapshot(
        session,
        owner_id="owner-1",
        provider_user_id="yahoo-user-1",
        league_id="123",
        season=2026,
        week=16,
        relevant_player_ids=frozenset({"p1", "o1"}),
        now=NOW,
    )
    assert opponent_id == "9"
    assert snapshot.verification_state == "provider_verified"
    assert snapshot.roster_player_ids == frozenset({"p1", "p2"})
    assert snapshot.opponent_roster_player_ids == frozenset({"o1", "o2"})
    assert snapshot.player_status == {"p1": "active", "o1": "active"}
    assert snapshot.opponent_eligible_positions["o1"] == ("QB",)
    request = build_matchup_decision_request(
        snapshot,
        evaluated_at=NOW,
        relevant_player_ids=frozenset({"p1", "o1"}),
    )
    assert request.scope.team_id == "8"
    assert request.scope.league_id == "123"


def test_builder_fails_closed_when_lineup_player_status_is_missing(session):
    setup_matchup(session)
    with pytest.raises(ValueError, match="player-status claim is missing"):
        build_authenticated_yahoo_matchup_snapshot(
            session,
            owner_id="owner-1",
            provider_user_id="yahoo-user-1",
            league_id="123",
            season=2026,
            week=16,
            relevant_player_ids=frozenset({"p1", "o2"}),
            now=NOW,
        )


def test_builder_rejects_profile_without_authenticated_oauth_provenance(session):
    setup_matchup(session)
    profile = session.query(LeagueProfileRow).filter_by(
        owner_id="owner-1", provider_league_id="123"
    ).one()
    profile.configuration["_dna"]["verification_source"] = "manual_import"
    session.flush()
    with pytest.raises(PermissionError, match="authenticated Yahoo OAuth provenance"):
        build_authenticated_yahoo_matchup_snapshot(
            session,
            owner_id="owner-1",
            provider_user_id="yahoo-user-1",
            league_id="123",
            season=2026,
            week=16,
            relevant_player_ids=frozenset({"p1", "o1"}),
            now=NOW,
        )


def test_builder_rejects_mismatched_yahoo_account_provenance(session):
    setup_matchup(session)
    profile = session.query(LeagueProfileRow).filter_by(
        owner_id="owner-1", provider_league_id="123"
    ).one()
    profile.configuration["_dna"]["provider_user_id"] = "different-yahoo-user"
    session.flush()
    with pytest.raises(PermissionError, match="authenticated Yahoo OAuth provenance"):
        build_authenticated_yahoo_matchup_snapshot(
            session,
            owner_id="owner-1",
            provider_user_id="yahoo-user-1",
            league_id="123",
            season=2026,
            week=16,
            relevant_player_ids=frozenset({"p1", "o1"}),
            now=NOW,
        )


def test_builder_rejects_malformed_yahoo_league_key(session):
    setup_matchup(session)
    profile = session.query(LeagueProfileRow).filter_by(
        owner_id="owner-1", provider_league_id="123"
    ).one()
    profile.configuration["_dna"]["league_key"] = "470.x.123"
    profile.configuration["_dna"]["team_key"] = "470.x.123.t.8"
    session.flush()
    with pytest.raises(PermissionError, match="authenticated Yahoo OAuth provenance"):
        build_authenticated_yahoo_matchup_snapshot(
            session,
            owner_id="owner-1",
            provider_user_id="yahoo-user-1",
            league_id="123",
            season=2026,
            week=16,
            relevant_player_ids=frozenset({"p1", "o1"}),
            now=NOW,
        )


def test_builder_rejects_cross_tenant_profile(session):
    setup_matchup(session)
    with pytest.raises(ValueError, match="profile is required"):
        build_authenticated_yahoo_matchup_snapshot(
            session,
            owner_id="other-owner",
            provider_user_id="yahoo-user-1",
            league_id="123",
            season=2026,
            week=16,
            relevant_player_ids=frozenset({"p1", "o1"}),
            now=NOW,
        )
