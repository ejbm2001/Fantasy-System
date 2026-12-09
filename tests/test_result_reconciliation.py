from datetime import UTC, datetime

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.db.base import Base
from app.db.models import PlayerCrosswalkRow
from app.db.predictions import PredictionOutcomeRow, PredictionRow
from app.integrations.nflverse_results import WeeklyPlayerResult
from app.services.result_reconciliation import preview_weekly_result_reconciliation


@pytest.fixture
def session():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        yield db
    engine.dispose()


def result(player_id="gsis-1", points=21.0, week=14):
    return WeeklyPlayerResult(
        player_id=player_id,
        season=2026,
        week=week,
        fantasy_points_ppr=points,
        source="nflverse:stats_player_week",
        source_record_id=f"nflverse:2026:REG:{week}:{player_id}",
        retrieved_at=datetime(2026, 12, 10, 12, tzinfo=UTC),
    )


def add_prediction(\n    session, *, owner="tenant-a", player="canonical-1", provider_player="gsis-1", scored=False\n):
    session.add(
        PlayerCrosswalkRow(
            provider="nflverse",
            provider_player_id="gsis-1",
            canonical_player_id=player,
        )
    )
    prediction = PredictionRow(
        owner_id=owner,
        prediction_key=f"projection-{player}",
        league_id="league-1",
        season=2026,
        week=14,
        season_type="REG",
        subject_type="player",
        subject_id=player,
        position="WR",
        prediction_type="projection",
        scoring_format="ppr",
        predicted_value=17.5,
        confidence=0.8,
        model_version="test-model",
        evidence_snapshot={},
        prediction_digest="a" * 64,
        issued_at=datetime(2026, 12, 10, 10, tzinfo=UTC),
        lock_at=datetime(2026, 12, 10, 12, tzinfo=UTC),
        kickoff_at=datetime(2026, 12, 10, 13, tzinfo=UTC),
    )
    session.add(prediction)
    session.flush()
    if scored:
        session.add(
            PredictionOutcomeRow(
                prediction_id=prediction.id,
                actual_value=21.0,
                actual_source="nflverse:stats_player_week",
                source_record_id="nflverse:2026:REG:14:gsis-1",
                retrieved_at=datetime(2026, 12, 10, 12, tzinfo=UTC),
                scored_at=datetime(2026, 12, 10, 12, tzinfo=UTC),
            )
        )
        session.flush()
    return prediction


def test_preview_classifies_unscored_same_and_corrected_rows_without_writes(session):
    pending = add_prediction(session)
    scored = add_prediction(\n        session, owner="tenant-a", player="canonical-2", provider_player="gsis-2", scored=True\n    )
    # Give the second canonical player its own provider identity.
    session.add(
        PlayerCrosswalkRow(
            provider="nflverse",
            provider_player_id="gsis-2",
            canonical_player_id="canonical-2",
        )
    )
    session.flush()

    rows = [
        result(),
        result(player_id="gsis-2"),
        result(player_id="gsis-2", points=24.0),
        result(player_id="unknown"),
    ]
    preview = preview_weekly_result_reconciliation(
        session, rows, owner_id="tenant-a", season=2026, week=14
    )

    assert preview["counts"] == {
        "ready_to_score": 1,
        "already_scored": 1,
        "correction_review": 1,
        "unmapped_player": 1,
    }
    assert preview["writes_performed"] == 0
    assert session.get(PredictionRow, pending.id).id == pending.id
    assert session.get(PredictionOutcomeRow, scored.id).actual_value == 21.0
    assert session.query(PredictionOutcomeRow).count() == 1


def test_preview_is_tenant_scoped_and_rejects_mixed_week_rows(session):
    add_prediction(session, owner="tenant-b")
    preview = preview_weekly_result_reconciliation(
        session, [result()], owner_id="tenant-a", season=2026, week=14
    )
    assert preview["counts"] == {"no_matching_prediction": 1}

    with pytest.raises(ValueError, match="does not match"):
        preview_weekly_result_reconciliation(
            session, [result(week=13)], owner_id="tenant-a", season=2026, week=14
        )
