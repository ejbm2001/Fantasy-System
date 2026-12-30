from datetime import UTC, datetime

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.db.base import Base
from app.db.models import PlayerCrosswalkRow
from app.db.predictions import PredictionOutcomeRow
from app.integrations.nflverse_results import WeeklyPlayerResult
from app.services.accuracy_reports import (
    _spearman,
    projection_accuracy_report,
    ranking_accuracy_report,
)
from app.services.prediction_ledger import record_outcome, record_prediction
from app.services.results_scoring import score_finalized_player_week


@pytest.fixture
def session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        yield db
    engine.dispose()


def add_prediction(session, owner, key, scoring_format="ppr"):
    return record_prediction(
        session,
        owner_id=owner,
        prediction_key=key,
        league_id="league-1",
        season=2026,
        week=14,
        subject_type="player",
        subject_id="canonical-player-1",
        position="RB",
        prediction_type="projection",
        scoring_format=scoring_format,
        predicted_value=17.5,
        confidence=0.8,
        model_version="dna-test-1",
        evidence_snapshot={"source": "test"},
        issued_at=datetime(2026, 12, 1, 12, tzinfo=UTC),
        lock_at=datetime(2026, 12, 6, 13, tzinfo=UTC),
        kickoff_at=datetime(2026, 12, 6, 13, 5, tzinfo=UTC),
    )


def player_result(points=21.0, source_record_id="nflverse:2026:14:nflverse-123"):
    return WeeklyPlayerResult(
        player_id="nflverse-123",
        season=2026,
        week=14,
        fantasy_points_ppr=points,
        source="nflverse:stats_player_week",
        source_record_id=source_record_id,
        retrieved_at=datetime(2026, 12, 10, 12, tzinfo=UTC),
    )


def add_crosswalk(session):
    session.add(
        PlayerCrosswalkRow(
            provider="nflverse",
            provider_player_id="nflverse-123",
            canonical_player_id="canonical-player-1",
        )
    )
    session.flush()


def test_weekly_scoring_requires_explicit_final_confirmation(session):
    with pytest.raises(ValueError, match="confirmed final"):
        score_finalized_player_week(
            session, [player_result()], owner_id="tenant-a", confirmed_final=False
        )


def test_weekly_scoring_uses_crosswalk_and_only_ppr_predictions(session):
    add_crosswalk(session)
    ppr = add_prediction(session, "tenant-a", "ppr-projection", "ppr")
    custom = add_prediction(session, "tenant-a", "custom-projection", "custom")
    count = score_finalized_player_week(
        session,
        [player_result()],
        owner_id="tenant-a",
        confirmed_final=True,
        scored_at=datetime(2026, 12, 10, 12, 1, tzinfo=UTC),
    )
    assert count == 1
    assert ppr.predicted_value == 17.5
    assert custom.id != ppr.id
    assert session.query(PredictionOutcomeRow).count() == 1


def test_weekly_scoring_never_crosses_tenant_boundary(session):
    add_crosswalk(session)
    tenant_a = add_prediction(session, "tenant-a", "tenant-a-projection")
    tenant_b = add_prediction(session, "tenant-b", "tenant-b-projection")

    count = score_finalized_player_week(
        session,
        [player_result()],
        owner_id="tenant-a",
        confirmed_final=True,
        scored_at=datetime(2026, 12, 10, 12, 1, tzinfo=UTC),
    )

    assert count == 1
    assert (
        session.query(PredictionOutcomeRow)
        .filter(PredictionOutcomeRow.prediction_id == tenant_a.id)
        .count()
        == 1
    )
    assert (
        session.query(PredictionOutcomeRow)
        .filter(PredictionOutcomeRow.prediction_id == tenant_b.id)
        .count()
        == 0
    )


def test_weekly_scoring_retry_is_idempotent(session):
    add_crosswalk(session)
    prediction = add_prediction(session, "tenant-a", "tenant-a-projection")

    first_count = score_finalized_player_week(
        session,
        [player_result()],
        owner_id="tenant-a",
        confirmed_final=True,
        scored_at=datetime(2026, 12, 10, 12, 1, tzinfo=UTC),
    )
    retry_count = score_finalized_player_week(
        session,
        [player_result()],
        owner_id="tenant-a",
        confirmed_final=True,
        scored_at=datetime(2026, 12, 10, 12, 1, tzinfo=UTC),
    )

    assert first_count == 1
    assert retry_count == 0
    assert (
        session.query(PredictionOutcomeRow)
        .filter(PredictionOutcomeRow.prediction_id == prediction.id)
        .count()
        == 1
    )


def test_weekly_scoring_rejects_changed_result_after_immutable_scoring(session):
    add_crosswalk(session)
    add_prediction(session, "tenant-a", "tenant-a-projection")
    score_finalized_player_week(
        session,
        [player_result()],
        owner_id="tenant-a",
        confirmed_final=True,
        scored_at=datetime(2026, 12, 10, 12, 1, tzinfo=UTC),
    )

    with pytest.raises(ValueError, match="conflicting finalized result"):
        score_finalized_player_week(
            session, [player_result(points=22.0)], owner_id="tenant-a", confirmed_final=True
        )


def test_weekly_scoring_rejects_changed_source_record_after_immutable_scoring(session):
    add_crosswalk(session)
    add_prediction(session, "tenant-a", "tenant-a-projection")
    score_finalized_player_week(
        session,
        [player_result()],
        owner_id="tenant-a",
        confirmed_final=True,
        scored_at=datetime(2026, 12, 10, 12, 1, tzinfo=UTC),
    )

    with pytest.raises(ValueError, match="conflicting finalized result"):
        score_finalized_player_week(
            session,
            [player_result(source_record_id="nflverse:corrected:2026:14:123")],
            owner_id="tenant-a",
            confirmed_final=True,
            scored_at=datetime(2026, 12, 10, 12, 1, tzinfo=UTC),
        )


def test_accuracy_report_is_tenant_scoped(session):
    a = add_prediction(session, "tenant-a", "tenant-a-pred")
    b = add_prediction(session, "tenant-b", "tenant-b-pred")
    retrieved = datetime(2026, 12, 10, 12, tzinfo=UTC)
    for row, actual in ((a, 21.0), (b, 99.0)):
        record_outcome(
            session,
            owner_id="tenant-a" if row is a else "tenant-b",
            prediction_id=row.id,
            actual_value=actual,
            actual_source="test-feed",
            source_record_id=f"test:{row.id}",
            retrieved_at=retrieved,
            scored_at=retrieved,
        )
    report = projection_accuracy_report(
        session, owner_id="tenant-a", season=2026, week=14, league_id="league-1"
    )
    assert report["count"] == 1
    assert report["mae"] == 3.5


def _record_ranking(
    session, *, owner, key, subject, rank, points, position="RB", week=14, league="league-1"
):
    issued = datetime(2026, 12, 1, 12, tzinfo=UTC)
    lock = datetime(2026, 12, 6, 13, tzinfo=UTC)
    kickoff = datetime(2026, 12, 6, 13, 5, tzinfo=UTC)
    row = record_prediction(
        session,
        owner_id=owner,
        prediction_key=key,
        league_id=league,
        season=2026,
        week=week,
        subject_type="player",
        subject_id=subject,
        position=position,
        prediction_type="ranking",
        scoring_format="ppr",
        predicted_value=rank,
        model_version="dna-rank-test-1",
        evidence_snapshot={"ranking_snapshot": "pre-kickoff"},
        issued_at=issued,
        lock_at=lock,
        kickoff_at=kickoff,
    )
    record_outcome(
        session,
        owner_id=owner,
        prediction_id=row.id,
        actual_value=points,
        actual_source="official-test-feed",
        source_record_id=f"result-{key}",
        retrieved_at=datetime(2026, 12, 10, 12, tzinfo=UTC),
        scored_at=datetime(2026, 12, 10, 12, tzinfo=UTC),
    )


def test_ranking_accuracy_reports_spearman_and_top_five_hit_rate(session):
    players = [
        ("p1", 1, 30.0),
        ("p2", 2, 20.0),
        ("p3", 3, 10.0),
        ("p4", 4, 5.0),
        ("p5", 5, 0.0),
        ("p6", 6, -2.0),
    ]
    for player_id, predicted_rank, actual_points in players:
        _record_ranking(
            session,
            owner="tenant-a",
            key=f"week14-rb-rank-{player_id}",
            subject=player_id,
            rank=predicted_rank,
            points=actual_points,
        )

    report = ranking_accuracy_report(
        session, owner_id="tenant-a", season=2026, week=14, position="rb", top_k=5
    )
    assert report["cohort_count"] == 1
    assert report["player_count"] == 6
    assert report["spearman_rank_correlation"] == pytest.approx(1.0)
    assert report["top_k_hits"] == 5
    assert report["top_k_total"] == 5
    assert report["top_k_hit_rate"] == pytest.approx(1.0)


def test_ranking_accuracy_does_not_include_other_tenants(session):
    for owner, key, player, rank, points in [
        ("tenant-a", "a1", "a-player-1", 1, 20.0),
        ("tenant-a", "a2", "a-player-2", 2, 10.0),
        ("tenant-b", "b1", "b-player-1", 1, 999.0),
        ("tenant-b", "b2", "b-player-2", 2, 1.0),
    ]:
        _record_ranking(
            session,
            owner=owner,
            key=key,
            subject=player,
            rank=rank,
            points=points,
        )

    report = ranking_accuracy_report(session, owner_id="tenant-a", season=2026, week=14)
    assert report["player_count"] == 2
    assert report["spearman_rank_correlation"] == pytest.approx(1.0)


def test_ranking_accuracy_empty_sample_is_unscored(session):
    report = ranking_accuracy_report(session, owner_id="tenant-a", season=2026, week=14)
    assert report["player_count"] == 0
    assert report["spearman_rank_correlation"] is None
    assert report["top_k_hit_rate"] is None


def test_ranking_forecasts_receive_final_outcomes_from_results_scorer(session):
    add_crosswalk(session)
    issued = datetime(2026, 12, 1, 12, tzinfo=UTC)
    lock = datetime(2026, 12, 6, 13, tzinfo=UTC)
    kickoff = datetime(2026, 12, 6, 13, 5, tzinfo=UTC)
    prediction = record_prediction(
        session,
        owner_id="tenant-a",
        prediction_key="week14-rb-rank-player1",
        league_id="league-1",
        season=2026,
        week=14,
        subject_type="player",
        subject_id="canonical-player-1",
        position="RB",
        prediction_type="ranking",
        scoring_format="ppr",
        predicted_value=1,
        model_version="dna-rank-test-1",
        evidence_snapshot={"ranking_snapshot": "pre-kickoff"},
        issued_at=issued,
        lock_at=lock,
        kickoff_at=kickoff,
    )

    count = score_finalized_player_week(
        session,
        [player_result()],
        owner_id="tenant-a",
        confirmed_final=True,
        scored_at=datetime(2026, 12, 10, 12, 1, tzinfo=UTC),
    )

    assert count == 1
    outcome = session.query(PredictionOutcomeRow).filter_by(prediction_id=prediction.id).one()
    assert outcome.actual_value == 21.0


def test_spearman_uses_average_ranks_for_ties():
    assert _spearman([1.0, 1.0, 3.0], [20.0, 20.0, 5.0]) == pytest.approx(1.0)
    assert _spearman([1.0, 2.0, 3.0], [5.0, 10.0, 20.0]) == pytest.approx(-1.0)
    assert _spearman([1.0, 1.0], [10.0, 5.0]) is None


def test_end_to_end_projection_lifecycle_capture_score_and_report(session):
    """Exercise the full offline forecast -> final result -> accuracy proof path."""
    add_crosswalk(session)
    prediction = add_prediction(session, "tenant-a", "lifecycle-projection")
    original_digest = prediction.prediction_digest

    scored = score_finalized_player_week(
        session,
        [player_result(points=21.0)],
        owner_id="tenant-a",
        confirmed_final=True,
        scored_at=datetime(2026, 12, 10, 12, 1, tzinfo=UTC),
    )

    report = projection_accuracy_report(
        session,
        owner_id="tenant-a",
        season=2026,
        week=14,
        league_id="league-1",
    )

    assert scored == 1
    assert report["count"] == 1
    assert report["mae"] == pytest.approx(3.5)
    assert report["rmse"] == pytest.approx(3.5)
    assert prediction.prediction_digest == original_digest
    assert prediction.predicted_value == 17.5

    outcome = (
        session.query(PredictionOutcomeRow)
        .filter(PredictionOutcomeRow.prediction_id == prediction.id)
        .one()
    )
    assert outcome.actual_value == 21.0
    assert outcome.actual_source == "nflverse:stats_player_week"
    assert outcome.source_record_id == "nflverse:2026:14:nflverse-123"

    # A repeated final-feed replay must not create a second outcome or alter the proof.
    replay_count = score_finalized_player_week(
        session,
        [player_result(points=21.0)],
        owner_id="tenant-a",
        confirmed_final=True,
        scored_at=datetime(2026, 12, 10, 12, 2, tzinfo=UTC),
    )
    assert replay_count == 0
    assert session.query(PredictionOutcomeRow).count() == 1
    assert prediction.prediction_digest == original_digest
