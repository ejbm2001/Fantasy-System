from datetime import UTC, datetime

import pytest
from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.base import Base
from app.db.predictions import WaiverDecisionOutcomeRow, WaiverDecisionRow
from app.services.waiver_accuracy import (
    record_waiver_decision,
    record_waiver_outcome,
    waiver_accuracy_report,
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
        "decision_key": "league-a-week14-add-player-a",
        "league_id": "league-a",
        "league_configuration_hash": "a" * 64,
        "season": 2026,
        "week": 14,
        "add_player_id": "player-add",
        "drop_player_id": "player-drop",
        "waiver_priority": 2,
        "move_intent": "temporary",
        "short_term_weeks": 2,
        "model_version": "dna-waiver-1",
        "add_projected_points": 15.5,
        "drop_projected_points": 8.0,
        "roster_snapshot": {"bench": ["player-drop"], "needs": ["RB"]},
        "evidence_snapshot": {"role": "verified", "injury": "verified"},
        "issued_at": datetime(2026, 12, 1, 12, tzinfo=UTC),
        "now": datetime(2026, 12, 1, 12, tzinfo=UTC),
        "waiver_deadline_at": datetime(2026, 12, 2, 12, tzinfo=UTC),
    }
    values.update(overrides)
    return values


def test_waiver_decision_captured_pre_deadline_with_digest(session):
    decision = record_waiver_decision(session, **decision_kwargs())
    assert len(decision.decision_digest) == 64
    assert decision.issued_at < decision.waiver_deadline_at
    assert decision.move_intent == "temporary"


def test_waiver_decision_rejects_late_or_invalid_moves(session):
    with pytest.raises(ValueError, match="before its deadline"):
        record_waiver_decision(
            session, **decision_kwargs(now=datetime(2026, 12, 2, 12, tzinfo=UTC))
        )
    with pytest.raises(ValueError, match="distinct"):
        record_waiver_decision(session, **decision_kwargs(drop_player_id="player-add"))
    with pytest.raises(ValueError, match="temporary or permanent"):
        record_waiver_decision(session, **decision_kwargs(move_intent="maybe"))


def test_waiver_decision_key_is_idempotent_and_digest_protected(session):
    first = record_waiver_decision(session, **decision_kwargs())
    assert record_waiver_decision(session, **decision_kwargs()).id == first.id
    retry_after_deadline = decision_kwargs(now=datetime(2026, 12, 3, 12, tzinfo=UTC))
    assert record_waiver_decision(session, **retry_after_deadline).id == first.id
    with pytest.raises(ValueError, match="different immutable snapshot"):
        record_waiver_decision(session, **decision_kwargs(add_projected_points=99))


def test_acquisition_and_horizon_outcomes_are_separate_and_immutable(session):
    decision = record_waiver_decision(session, **decision_kwargs())
    retrieved = datetime(2026, 12, 10, 12, tzinfo=UTC)
    outcome = record_waiver_outcome(
        session,
        decision_id=decision.id,
        acquisition_status="acquired",
        acquisition_source="yahoo-transactions",
        acquisition_record_id="claim-123",
        horizon_weeks=1,
        add_actual_points=22,
        drop_actual_points=7,
        add_actual_source="official-stats",
        drop_actual_source="official-stats",
        add_source_record_id="added-week14",
        drop_source_record_id="dropped-week14",
        retrieved_at=retrieved,
        scored_at=datetime(2026, 12, 10, 12, 5, tzinfo=UTC),
    )
    assert outcome.add_actual_points == 22
    with pytest.raises(ValueError, match="already recorded"):
        record_waiver_outcome(
            session,
            decision_id=decision.id,
            acquisition_status="acquired",
            acquisition_source="yahoo-transactions",
            acquisition_record_id="claim-123",
            horizon_weeks=1,
            retrieved_at=retrieved,
            scored_at=datetime(2026, 12, 10, 12, 5, tzinfo=UTC),
        )
    report = waiver_accuracy_report(
        session, owner_id="tenant-a", season=2026, league_id="league-a", horizon_weeks=1
    )
    assert report["decisions"] == 1
    assert report["acquired"] == 1
    assert report["acquisition_rate"] == 1
    assert report["add_wins"] == 1
    assert report["average_points_delta"] == 15


def test_failed_claim_is_counted_but_not_given_fake_player_value(session):
    decision = record_waiver_decision(session, **decision_kwargs())
    with pytest.raises(ValueError, match="before the waiver deadline"):
        record_waiver_outcome(
            session,
            decision_id=decision.id,
            acquisition_status="unknown",
            acquisition_source="provider",
            acquisition_record_id="premature-claim-check",
            horizon_weeks=1,
            retrieved_at=datetime(2026, 12, 2, 11, 59, tzinfo=UTC),
            scored_at=datetime(2026, 12, 2, 12, tzinfo=UTC),
        )
    record_waiver_outcome(
        session,
        decision_id=decision.id,
        acquisition_status="not_acquired",
        acquisition_source="yahoo-transactions",
        acquisition_record_id="claim-lost",
        horizon_weeks=1,
        retrieved_at=datetime(2026, 12, 3, 12, tzinfo=UTC),
        scored_at=datetime(2026, 12, 3, 12, 1, tzinfo=UTC),
    )
    report = waiver_accuracy_report(session, owner_id="tenant-a", season=2026)
    assert report["not_acquired"] == 1
    assert report["scored_outcomes"] == 0
    assert report["average_points_delta"] is None


def test_waiver_report_is_tenant_and_league_scoped(session):
    first = record_waiver_decision(session, **decision_kwargs())
    second = record_waiver_decision(
        session,
        **decision_kwargs(owner_id="tenant-b", decision_key="league-b-move", league_id="league-b"),
    )
    retrieved = datetime(2026, 12, 10, 12, tzinfo=UTC)
    for row, add, drop in ((first, 18, 9), (second, 1, 30)):
        record_waiver_outcome(
            session,
            decision_id=row.id,
            acquisition_status="acquired",
            acquisition_source="provider",
            acquisition_record_id=f"claim-{row.id}",
            horizon_weeks=1,
            add_actual_points=add,
            drop_actual_points=drop,
            add_actual_source="stats",
            drop_actual_source="stats",
            add_source_record_id=f"add-{row.id}",
            drop_source_record_id=f"drop-{row.id}",
            retrieved_at=retrieved,
            scored_at=datetime(2026, 12, 10, 12, 1, tzinfo=UTC),
        )
    report = waiver_accuracy_report(session, owner_id="tenant-a", season=2026, league_id="league-a")
    assert report["decisions"] == 1
    assert report["average_points_delta"] == 9
    assert session.query(WaiverDecisionOutcomeRow).count() == 2


def test_database_rejects_duplicate_waiver_decision_key(session):
    first = record_waiver_decision(session, **decision_kwargs())
    duplicate = WaiverDecisionRow(
        **{
            column.key: getattr(first, column.key)
            for column in WaiverDecisionRow.__table__.columns
            if column.key != "id"
        }
    )
    session.add(duplicate)
    with pytest.raises(IntegrityError):
        session.flush()
    session.rollback()


def test_database_rejects_duplicate_waiver_outcome_horizon(session):
    decision = record_waiver_decision(session, **decision_kwargs())
    retrieved = datetime(2026, 12, 10, 12, tzinfo=UTC)
    first = record_waiver_outcome(
        session,
        decision_id=decision.id,
        acquisition_status="acquired",
        acquisition_source="provider",
        acquisition_record_id="claim-first",
        horizon_weeks=1,
        add_actual_points=22,
        drop_actual_points=7,
        add_actual_source="official-stats",
        drop_actual_source="official-stats",
        add_source_record_id="added-week14",
        drop_source_record_id="dropped-week14",
        retrieved_at=retrieved,
        scored_at=datetime(2026, 12, 10, 12, 5, tzinfo=UTC),
    )
    duplicate = WaiverDecisionOutcomeRow(
        **{
            column.key: getattr(first, column.key)
            for column in WaiverDecisionOutcomeRow.__table__.columns
            if column.key != "id"
        }
    )
    session.add(duplicate)
    with pytest.raises(IntegrityError):
        session.flush()
    session.rollback()


def test_waiver_capture_recovers_identical_concurrent_insert(session, monkeypatch):
    first = record_waiver_decision(session, **decision_kwargs())
    original_scalar = session.scalar
    hide_first_lookup = True

    def scalar(statement, *args, **kwargs):
        nonlocal hide_first_lookup
        if hide_first_lookup:
            hide_first_lookup = False
            return None
        return original_scalar(statement, *args, **kwargs)

    monkeypatch.setattr(session, "scalar", scalar)
    replay = record_waiver_decision(session, **decision_kwargs())

    assert replay.id == first.id


def test_waiver_capture_rejects_racing_changed_snapshot(session, monkeypatch):
    record_waiver_decision(session, **decision_kwargs())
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
        record_waiver_decision(session, **decision_kwargs(add_projected_points=99.0))


def test_waiver_outcome_recovers_identical_concurrent_insert(session, monkeypatch):
    decision = record_waiver_decision(session, **decision_kwargs())
    retrieved = datetime(2026, 12, 10, 12, tzinfo=UTC)
    outcome_kwargs = {
        "decision_id": decision.id,
        "acquisition_status": "acquired",
        "acquisition_source": "provider",
        "acquisition_record_id": "claim-race",
        "horizon_weeks": 1,
        "add_actual_points": 22,
        "drop_actual_points": 7,
        "add_actual_source": "official-stats",
        "drop_actual_source": "official-stats",
        "add_source_record_id": "added-week14",
        "drop_source_record_id": "dropped-week14",
        "retrieved_at": retrieved,
        "scored_at": datetime(2026, 12, 10, 12, 5, tzinfo=UTC),
    }
    first = record_waiver_outcome(session, **outcome_kwargs)
    original_scalar = session.scalar
    hide_first_lookup = True

    def scalar(statement, *args, **kwargs):
        nonlocal hide_first_lookup
        if hide_first_lookup:
            hide_first_lookup = False
            return None
        return original_scalar(statement, *args, **kwargs)

    monkeypatch.setattr(session, "scalar", scalar)
    replay = record_waiver_outcome(session, **outcome_kwargs)

    assert replay.id == first.id


def test_waiver_outcome_rejects_racing_changed_evidence(session, monkeypatch):
    decision = record_waiver_decision(session, **decision_kwargs())
    retrieved = datetime(2026, 12, 10, 12, tzinfo=UTC)
    outcome_kwargs = {
        "decision_id": decision.id,
        "acquisition_status": "acquired",
        "acquisition_source": "provider",
        "acquisition_record_id": "claim-race",
        "horizon_weeks": 1,
        "add_actual_points": 22,
        "drop_actual_points": 7,
        "add_actual_source": "official-stats",
        "drop_actual_source": "official-stats",
        "add_source_record_id": "added-week14",
        "drop_source_record_id": "dropped-week14",
        "retrieved_at": retrieved,
        "scored_at": datetime(2026, 12, 10, 12, 5, tzinfo=UTC),
    }
    record_waiver_outcome(session, **outcome_kwargs)
    original_scalar = session.scalar
    hide_first_lookup = True

    def scalar(statement, *args, **kwargs):
        nonlocal hide_first_lookup
        if hide_first_lookup:
            hide_first_lookup = False
            return None
        return original_scalar(statement, *args, **kwargs)

    monkeypatch.setattr(session, "scalar", scalar)
    with pytest.raises(ValueError, match="different evidence"):
        record_waiver_outcome(
            session,
            **{**outcome_kwargs, "add_actual_points": 99.0},
        )


def test_waiver_report_calibrates_recorded_probability_against_paired_actual(session):
    decision = record_waiver_decision(
        session,
        **decision_kwargs(
            evidence_snapshot={
                "optimizer_result": {
                    "probability_add_outscores_drop_short_term": 0.6,
                    "probability_add_outscores_drop_over_horizon": 0.7,
                }
            }
        ),
    )
    record_waiver_outcome(
        session,
        decision_id=decision.id,
        acquisition_status="acquired",
        acquisition_source="provider",
        acquisition_record_id="claim-calibration",
        horizon_weeks=2,
        add_actual_points=30,
        drop_actual_points=20,
        add_actual_source="official-stats",
        drop_actual_source="official-stats",
        add_source_record_id="add-two-week",
        drop_source_record_id="drop-two-week",
        retrieved_at=datetime(2026, 12, 20, 12, tzinfo=UTC),
        scored_at=datetime(2026, 12, 20, 12, 5, tzinfo=UTC),
    )

    report = waiver_accuracy_report(
        session,
        owner_id="tenant-a",
        season=2026,
        league_id="league-a",
        horizon_weeks=2,
    )

    assert report["acquired"] == 1
    assert report["acquisition_rate"] == 1.0
    assert report["calibration_sample_size"] == 1
    assert report["mean_predicted_add_win_probability"] == pytest.approx(0.6)
    assert report["observed_add_win_rate"] == 1.0
    assert report["brier_score"] == pytest.approx(0.16)


def test_waiver_report_excludes_missing_or_invalid_calibration_probabilities(session):
    decision = record_waiver_decision(
        session,
        **decision_kwargs(
            evidence_snapshot={
                "optimizer_result": {
                    "probability_add_outscores_drop_short_term": 1.5
                }
            },
        ),
    )
    record_waiver_outcome(
        session,
        decision_id=decision.id,
        acquisition_status="acquired",
        acquisition_source="provider",
        acquisition_record_id="claim-invalid-probability",
        horizon_weeks=2,
        add_actual_points=10,
        drop_actual_points=12,
        add_actual_source="official-stats",
        drop_actual_source="official-stats",
        add_source_record_id="add-invalid",
        drop_source_record_id="drop-invalid",
        retrieved_at=datetime(2026, 12, 20, 12, tzinfo=UTC),
        scored_at=datetime(2026, 12, 20, 12, 5, tzinfo=UTC),
    )

    report = waiver_accuracy_report(
        session, owner_id="tenant-a", season=2026, horizon_weeks=2
    )

    assert report["scored_outcomes"] == 1
    assert report["calibration_sample_size"] == 0
    assert report["brier_score"] is None
