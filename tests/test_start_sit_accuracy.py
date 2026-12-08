from datetime import UTC, datetime

import pytest
from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.base import Base
from app.db.models import PlayerCrosswalkRow
from app.db.predictions import StartSitDecisionOutcomeRow, StartSitDecisionRow
from app.integrations.nflverse_results import WeeklyPlayerResult
from app.services.results_scoring import score_finalized_player_week
from app.services.start_sit_accuracy import (
    record_start_sit_decision,
    record_start_sit_outcome,
    start_sit_accuracy_report,
)


@pytest.fixture
def session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        yield db
    engine.dispose()


def decision_kwargs(**overrides):
    values = {
        "owner_id": "tenant-a",
        "decision_key": "league-a-week14-flex-v1",
        "league_id": "league-a",
        "league_configuration_hash": "a" * 64,
        "league_truth_verified": True,
        "season": 2026,
        "week": 14,
        "lineup_slot": "FLEX",
        "scoring_format": "ppr",
        "recommended_player_id": "canonical-a",
        "alternative_player_id": "canonical-b",
        "recommended_position": "RB",
        "alternative_position": "WR",
        "recommended_eligibility_verified": True,
        "alternative_eligibility_verified": True,
        "recommended_projected_points": 16.5,
        "alternative_projected_points": 14.2,
        "confidence": 0.78,
        "model_version": "dna-start-sit-1",
        "roster_snapshot": {"eligible_players": ["canonical-a", "canonical-b"]},
        "evidence_snapshot": {"injury_check": "verified", "usage_check": "verified"},
        "issued_at": datetime(2026, 12, 1, 12, tzinfo=UTC),
        "now": datetime(2026, 12, 1, 12, tzinfo=UTC),
        "lock_at": datetime(2026, 12, 6, 13, tzinfo=UTC),
        "recommended_kickoff_at": datetime(2026, 12, 6, 13, 5, tzinfo=UTC),
        "alternative_kickoff_at": datetime(2026, 12, 6, 16, 25, tzinfo=UTC),
    }
    values.update(overrides)
    return values


def add_crosswalk(session):
    session.add_all(
        [
            PlayerCrosswalkRow(
                provider="nflverse",
                provider_player_id="nflverse-a",
                canonical_player_id="canonical-a",
            ),
            PlayerCrosswalkRow(
                provider="nflverse",
                provider_player_id="nflverse-b",
                canonical_player_id="canonical-b",
            ),
        ]
    )
    session.flush()


def results(recommended=12.0, alternative=20.0):
    retrieved = datetime(2026, 12, 10, 12, tzinfo=UTC)
    return [
        WeeklyPlayerResult(
            player_id="nflverse-a",
            season=2026,
            week=14,
            fantasy_points_ppr=recommended,
            source="nflverse:stats_player_week",
            source_record_id="nflverse:2026:REG:14:nflverse-a",
            retrieved_at=retrieved,
        ),
        WeeklyPlayerResult(
            player_id="nflverse-b",
            season=2026,
            week=14,
            fantasy_points_ppr=alternative,
            source="nflverse:stats_player_week",
            source_record_id="nflverse:2026:REG:14:nflverse-b",
            retrieved_at=retrieved,
        ),
    ]


def test_decision_is_captured_before_both_kickoffs_with_digest(session):
    row = record_start_sit_decision(session, **decision_kwargs())
    assert len(row.decision_digest) == 64
    assert row.issued_at < row.lock_at
    assert row.lock_at < row.recommended_kickoff_at
    assert row.lock_at < row.alternative_kickoff_at


def test_decision_rejects_same_player_or_late_lineup_lock(session):
    with pytest.raises(ValueError, match="different"):
        record_start_sit_decision(
            session,
            **decision_kwargs(alternative_player_id="canonical-a"),
        )
    with pytest.raises(ValueError, match="verified league"):
        record_start_sit_decision(session, **decision_kwargs(league_truth_verified=False))
    with pytest.raises(ValueError, match="both players"):
        record_start_sit_decision(
            session, **decision_kwargs(alternative_eligibility_verified=False)
        )
    with pytest.raises(ValueError, match="captured before lineup lock"):
        record_start_sit_decision(
            session,
            **decision_kwargs(now=datetime(2026, 12, 6, 13, 6, tzinfo=UTC)),
        )
    with pytest.raises(ValueError, match="no later"):
        record_start_sit_decision(
            session,
            **decision_kwargs(lock_at=datetime(2026, 12, 6, 13, 10, tzinfo=UTC)),
        )


def test_decision_key_is_idempotent_but_cannot_be_reused_for_changed_evidence(session):
    first = record_start_sit_decision(session, **decision_kwargs())
    replay = record_start_sit_decision(session, **decision_kwargs())
    assert replay.id == first.id
    with pytest.raises(ValueError, match="different immutable snapshot"):
        record_start_sit_decision(
            session,
            **decision_kwargs(recommended_projected_points=99.0),
        )


def test_weekly_results_score_paired_start_sit_counterfactual(session):
    add_crosswalk(session)
    decision = record_start_sit_decision(session, **decision_kwargs())

    # The weekly scorer also records start/sit outcomes, separately from player projections.
    prediction_count = score_finalized_player_week(
        session,
        results(),
        owner_id="tenant-a",
        confirmed_final=True,
        scored_at=datetime(2026, 12, 10, 12, 1, tzinfo=UTC),
    )

    assert prediction_count == 0
    outcome = session.query(StartSitDecisionOutcomeRow).filter_by(decision_id=decision.id).one()
    assert outcome.recommended_actual_points == 12.0
    assert outcome.alternative_actual_points == 20.0

    report = start_sit_accuracy_report(
        session, owner_id="tenant-a", season=2026, week=14, league_id="league-a"
    )
    assert report["scored_decisions"] == 1
    assert report["recommendation_wins"] == 0
    assert report["recommendation_losses"] == 1
    assert report["ties"] == 0
    assert report["decision_win_rate"] == 0.0
    assert report["average_points_delta"] == -8.0
    assert report["total_points_delta"] == -8.0


def test_decision_is_not_scored_until_both_players_have_results(session):
    add_crosswalk(session)
    decision = record_start_sit_decision(session, **decision_kwargs())
    count = score_finalized_player_week(
        session,
        results()[:1],
        owner_id="tenant-a",
        confirmed_final=True,
        scored_at=datetime(2026, 12, 10, 12, 1, tzinfo=UTC),
    )
    assert count == 0
    assert session.query(StartSitDecisionOutcomeRow).filter_by(decision_id=decision.id).count() == 0


def test_start_sit_report_is_tenant_and_league_scoped(session):
    first = record_start_sit_decision(session, **decision_kwargs())
    second = record_start_sit_decision(
        session,
        **decision_kwargs(
            owner_id="tenant-b",
            decision_key="league-b-week14-flex-v1",
            league_id="league-b",
        ),
    )
    retrieved = datetime(2026, 12, 10, 12, tzinfo=UTC)
    for row, rec_points, alt_points in ((first, 18.0, 10.0), (second, 1.0, 30.0)):
        record_start_sit_outcome(
            session,
            decision_id=row.id,
            recommended_actual_points=rec_points,
            alternative_actual_points=alt_points,
            recommended_actual_source="official-feed",
            alternative_actual_source="official-feed",
            recommended_source_record_id=f"rec-{row.id}",
            alternative_source_record_id=f"alt-{row.id}",
            recommended_retrieved_at=retrieved,
            alternative_retrieved_at=retrieved,
            scored_at=datetime(2026, 12, 10, 12, 1, tzinfo=UTC),
        )

    report = start_sit_accuracy_report(
        session, owner_id="tenant-a", season=2026, league_id="league-a"
    )
    assert report["scored_decisions"] == 1
    assert report["recommendation_wins"] == 1
    assert report["decision_win_rate"] == 1.0
    assert report["average_points_delta"] == 8.0


def test_start_sit_outcome_rejects_scoring_before_retrieval(session):
    decision = record_start_sit_decision(session, **decision_kwargs())
    with pytest.raises(ValueError, match="cannot precede either"):
        record_start_sit_outcome(
            session,
            decision_id=decision.id,
            recommended_actual_points=10,
            alternative_actual_points=8,
            recommended_actual_source="feed",
            alternative_actual_source="feed",
            recommended_source_record_id="rec",
            alternative_source_record_id="alt",
            recommended_retrieved_at=datetime(2026, 12, 10, 12, tzinfo=UTC),
            alternative_retrieved_at=datetime(2026, 12, 10, 12, tzinfo=UTC),
            scored_at=datetime(2026, 12, 10, 11, 59, tzinfo=UTC),
        )


def test_database_rejects_duplicate_start_sit_decision_key(session):
    first = record_start_sit_decision(session, **decision_kwargs())
    duplicate = StartSitDecisionRow(
        **{
            column.key: getattr(first, column.key)
            for column in StartSitDecisionRow.__table__.columns
            if column.key != "id"
        }
    )
    session.add(duplicate)
    with pytest.raises(IntegrityError):
        session.flush()
    session.rollback()


def test_database_rejects_duplicate_start_sit_outcome(session):
    decision = record_start_sit_decision(session, **decision_kwargs())
    retrieved = datetime(2026, 12, 10, 12, tzinfo=UTC)
    first = record_start_sit_outcome(
        session,
        decision_id=decision.id,
        recommended_actual_points=12,
        alternative_actual_points=20,
        recommended_actual_source="official-feed",
        alternative_actual_source="official-feed",
        recommended_source_record_id="recommended-1",
        alternative_source_record_id="alternative-1",
        recommended_retrieved_at=retrieved,
        alternative_retrieved_at=retrieved,
        scored_at=datetime(2026, 12, 10, 12, 1, tzinfo=UTC),
    )
    duplicate = StartSitDecisionOutcomeRow(
        **{
            column.key: getattr(first, column.key)
            for column in StartSitDecisionOutcomeRow.__table__.columns
            if column.key != "id"
        }
    )
    session.add(duplicate)
    with pytest.raises(IntegrityError):
        session.flush()
    session.rollback()

def test_start_sit_capture_recovers_identical_concurrent_insert(session, monkeypatch):
    first = record_start_sit_decision(session, **decision_kwargs())
    original_scalar = session.scalar
    hide_first_lookup = True

    def scalar(statement, *args, **kwargs):
        nonlocal hide_first_lookup
        if hide_first_lookup:
            hide_first_lookup = False
            return None
        return original_scalar(statement, *args, **kwargs)

    monkeypatch.setattr(session, "scalar", scalar)
    replay = record_start_sit_decision(session, **decision_kwargs())

    assert replay.id == first.id


def test_start_sit_capture_rejects_racing_changed_snapshot(session, monkeypatch):
    record_start_sit_decision(session, **decision_kwargs())
    original_scalar = session.scalar
    hide_first_lookup = True

    def scalar(statement, *args, **kwargs):
        nonlocal hide_first_lookup
        if hide_first_lookup:
            hide_first_lookup = False
            return None
        return original_scalar(statement, *args, **kwargs)

    monkeypatch.setattr(session, "scalar", scalar)
    with pytest.raises(ValueError, match="different immutable snapshot"):
        record_start_sit_decision(session, **decision_kwargs(, recommended_projected_points=99.0))

