from datetime import UTC, datetime

import pytest
from sqlalchemy import create_engine, select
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


def add_prediction(
    session,
    *,
    owner="tenant-a",
    player="canonical-1",
    provider_player="gsis-1",
    scored=False,
    league_id="league-1",
):
    crosswalk = session.scalar(
        select(PlayerCrosswalkRow).where(
            PlayerCrosswalkRow.provider == "nflverse",
            PlayerCrosswalkRow.provider_player_id == provider_player,
        )
    )
    if crosswalk is None:
        session.add(
            PlayerCrosswalkRow(
                provider="nflverse",
                provider_player_id=provider_player,
                canonical_player_id=player,
            )
        )
    prediction = PredictionRow(
        owner_id=owner,
        prediction_key=f"projection-{player}-{league_id}",
        league_id=league_id,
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
                source_record_id=f"nflverse:2026:REG:14:{provider_player}",
                retrieved_at=datetime(2026, 12, 10, 12, tzinfo=UTC),
                scored_at=datetime(2026, 12, 10, 12, tzinfo=UTC),
            )
        )
        session.flush()
    return prediction


def test_preview_classifies_unscored_same_and_corrected_rows_without_writes(session):
    pending = add_prediction(session)
    scored = add_prediction(
        session,
        owner="tenant-a",
        player="canonical-2",
        provider_player="gsis-2",
        scored=True,
    )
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
    outcome = session.scalar(
        select(PredictionOutcomeRow).where(PredictionOutcomeRow.prediction_id == scored.id)
    )
    assert outcome.actual_value == 21.0
    assert session.query(PredictionOutcomeRow).count() == 1


def test_partial_scoring_across_leagues_remains_ready_to_score(session):
    add_prediction(session, scored=True, league_id="league-1")
    pending = add_prediction(session, league_id="league-2")

    preview = preview_weekly_result_reconciliation(
        session, [result()], owner_id="tenant-a", season=2026, week=14
    )

    assert preview["counts"] == {"ready_to_score": 1}
    assert set(preview["items"][0]["prediction_ids"]) == {
        pending.id,
        session.scalar(select(PredictionRow.id).where(PredictionRow.league_id == "league-1")),
    }
    assert preview["writes_performed"] == 0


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



def test_conflicting_result_in_one_league_blocks_owner_batch_without_crossing_tenants(session):
    scored = add_prediction(session, scored=True, league_id="league-1")
    pending = add_prediction(session, league_id="league-2")
    other_owner = add_prediction(session, owner="tenant-b", league_id="other-owner-league")
    existing_outcome = session.scalar(
        select(PredictionOutcomeRow).where(
            PredictionOutcomeRow.prediction_id == scored.id
        )
    )
    existing_outcome.actual_value = 18.0
    session.flush()

    preview = preview_weekly_result_reconciliation(
        session, [result()], owner_id="tenant-a", season=2026, week=14
    )

    assert preview["counts"] == {"correction_review": 1}
    assert set(preview["items"][0]["prediction_ids"]) == {scored.id, pending.id}
    assert other_owner.id not in preview["items"][0]["prediction_ids"]
    assert existing_outcome.actual_value == 18.0
    assert session.scalar(
        select(PredictionOutcomeRow).where(
            PredictionOutcomeRow.prediction_id == other_owner.id
        )
    ) is None
    assert preview["writes_performed"] == 0
