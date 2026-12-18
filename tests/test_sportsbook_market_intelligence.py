from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.db.base import Base
from app.db.sportsbook import SportsbookMarketSnapshotRow
from app.services.sportsbook_market_intelligence import (
    SportsbookMarketObservation,
    evaluate_sportsbook_market_intelligence,
    persist_sportsbook_observation,
)

NOW = datetime(2026, 12, 18, 15, 0, tzinfo=UTC)
KICKOFF = NOW + timedelta(hours=3)


def observation(phase="current", **overrides):
    values = {
        "game_id": "2026-W16-BUF-KC",
        "season": 2026,
        "week": 16,
        "home_team": "BUF",
        "away_team": "KC",
        "provider": "synthetic-provider",
        "sportsbook": "Synthetic Sportsbook",
        "source_record_id": f"record-{phase}",
        "retrieved_at": NOW - timedelta(minutes=20),
        "kickoff_at": KICKOFF,
        "phase": phase,
        "game_total_points": 48.5,
        "home_spread": -3.5,
        "over_handle_pct": 65.0,
        "under_handle_pct": 35.0,
        "over_ticket_pct": 72.0,
        "under_ticket_pct": 28.0,
        "home_spread_handle_pct": 60.0,
        "away_spread_handle_pct": 40.0,
        "home_spread_ticket_pct": 75.0,
        "away_spread_ticket_pct": 25.0,
        "total_handle_usd": 125000.0,
        "handle_amount_basis": "reported",
        "ticket_count": 2400,
        "confidence": 0.9,
    }
    if phase == "opening":
        values.update(
            source_record_id="record-opening",
            retrieved_at=NOW - timedelta(hours=4),
            game_total_points=46.5,
            home_spread=-5.5,
            over_handle_pct=None,
            under_handle_pct=None,
            over_ticket_pct=None,
            under_ticket_pct=None,
            home_spread_handle_pct=None,
            away_spread_handle_pct=None,
            home_spread_ticket_pct=None,
            away_spread_ticket_pct=None,
            total_handle_usd=None,
            handle_amount_basis=None,
            ticket_count=None,
        )
    if phase == "closing":
        values.update(
            source_record_id="record-closing",
            game_total_points=49.5,
            home_spread=-2.5,
        )
    values.update(overrides)
    return SportsbookMarketObservation.model_validate(values)


def test_tracks_over_under_handle_separately_from_ticket_percentages():
    result = evaluate_sportsbook_market_intelligence(
        [observation()], now=NOW
    )
    book = result["sportsbooks"][0]
    assert book["betting_splits"]["over_handle_pct"] == 65.0
    assert book["betting_splits"]["over_ticket_pct"] == 72.0
    assert book["betting_splits"]["total_handle_usd"] == 125000.0
    assert book["betting_splits"]["handle_amount_basis"] == "reported"


def test_underdog_points_implied_totals_and_market_comparison_are_exposed():
    result = evaluate_sportsbook_market_intelligence(
        [observation()], now=NOW, dna_home_margin=7.0, dna_game_total=51.0
    )
    consensus = result["market_consensus"]
    assert consensus["underdog"] == {"team": "KC", "points_received": 3.5}
    assert consensus["home_implied_team_total"] == 26.0
    assert consensus["away_implied_team_total"] == 22.5
    assert result["dna_market_comparison"]["home_margin_difference_dna_minus_market"] == 3.5
    assert result["dna_market_comparison"]["game_total_difference_dna_minus_market"] == 2.5


def test_detects_reverse_line_movement_against_public_over_and_home_favorite():
    opening = observation(
        "opening",
        game_total_points=51.5,
        home_spread=-4.5,
    )
    current = observation(
        "current",
        game_total_points=48.5,
        home_spread=-2.5,
        over_ticket_pct=70.0,
        under_ticket_pct=30.0,
        home_spread_ticket_pct=70.0,
        away_spread_ticket_pct=30.0,
    )
    result = evaluate_sportsbook_market_intelligence([opening, current], now=NOW)
    assert "reverse_line_movement_against_over_ticket_majority" in result["signals"]
    assert "reverse_line_movement_against_home_ticket_majority" in result["signals"]


def test_divergence_and_coverage_score_are_explained():
    result = evaluate_sportsbook_market_intelligence(
        [
            observation(over_handle_pct=60.0, under_handle_pct=40.0),
            observation("opening"),
        ],
        now=NOW,
    )
    assert "over_handle_ticket_divergence" in result["signals"]
    assert "home_spread_handle_ticket_divergence" in result["signals"]
    assert result["market_intelligence_score"] == 75
    assert result["score_definition"].startswith("Unweighted evidence-coverage")


@pytest.mark.parametrize(
    "overrides",
    [
        {"over_handle_pct": 80.0, "under_handle_pct": 10.0},
        {"over_ticket_pct": 80.0, "under_ticket_pct": None},
        {"total_handle_usd": 1000.0, "handle_amount_basis": None},
        {"total_handle_usd": 1000.0, "handle_amount_basis": "estimated"},
        {"over_odds_american": 0},
    ],
)
def test_rejects_unreconciled_or_misrepresented_market_data(overrides):
    with pytest.raises(ValueError):
        observation(**overrides)


def test_estimated_handle_requires_method_and_is_labeled():
    item = observation(
        total_handle_usd=1000.0,
        handle_amount_basis="estimated",
        handle_estimate_method="Synthetic test estimate",
    )
    assert item.handle_amount_basis == "estimated"
    assert item.handle_estimate_method == "Synthetic test estimate"


def test_rejects_mixed_games_duplicate_phases_and_stale_current_data():
    with pytest.raises(ValueError, match="same game"):
        evaluate_sportsbook_market_intelligence(
            [observation(), observation("opening", game_id="different-game")], now=NOW
        )
    with pytest.raises(ValueError, match="duplicate"):
        evaluate_sportsbook_market_intelligence(
            [observation(), observation()], now=NOW
        )
    with pytest.raises(ValueError, match="stale"):
        evaluate_sportsbook_market_intelligence(
            [observation(retrieved_at=NOW - timedelta(hours=7))], now=NOW
        )


def test_persists_observations_idempotently_and_rejects_source_record_reuse():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        record = observation()
        first_id = persist_sportsbook_observation(session, record)
        session.commit()
        retry_id = persist_sportsbook_observation(session, record)
        assert retry_id == first_id
        changed = record.model_copy(update={"game_total_points": 50.5})
        with pytest.raises(ValueError, match="reused"):
            persist_sportsbook_observation(session, changed)
        stored = session.scalar(select(SportsbookMarketSnapshotRow))
        assert stored.snapshot["over_handle_pct"] == 65.0
        assert len(stored.snapshot_sha256) == 64



def test_reverse_line_movement_uses_handle_majority_separately_from_ticket_majority():
    opening = observation("opening", game_total_points=51.5, home_spread=-4.5)
    current = observation(
        "current",
        game_total_points=48.5,
        home_spread=-2.5,
        over_ticket_pct=40.0,
        under_ticket_pct=60.0,
        over_handle_pct=70.0,
        under_handle_pct=30.0,
        home_spread_ticket_pct=40.0,
        away_spread_ticket_pct=60.0,
        home_spread_handle_pct=75.0,
        away_spread_handle_pct=25.0,
    )
    result = evaluate_sportsbook_market_intelligence([opening, current], now=NOW)
    assert "reverse_line_movement_against_over_handle_majority" in result["signals"]
    assert "reverse_line_movement_against_home_handle_majority" in result["signals"]
    assert "reverse_line_movement_against_under_ticket_majority" not in result["signals"]
    assert "reverse_line_movement_against_away_ticket_majority" not in result["signals"]


def test_reports_market_specific_handle_and_clearly_labeled_derived_side_amounts():
    item = observation(
        over_under_market_handle_usd=200000.0,
        over_under_handle_basis="reported",
        spread_market_handle_usd=150000.0,
        spread_handle_basis="reported",
    )
    result = evaluate_sportsbook_market_intelligence([item], now=NOW)
    splits = result["sportsbooks"][0]["betting_splits"]
    assert splits["derived_side_handle_usd"]["over"] == 130000.0
    assert splits["derived_side_handle_usd"]["under"] == 70000.0
    assert splits["derived_side_handle_usd"]["home_spread"] == 90000.0
    assert splits["derived_side_handle_usd"]["away_spread"] == 60000.0
    assert "derived_estimate" in splits["derived_side_handle_usd"]["basis"]


def test_market_specific_estimated_handle_requires_method():
    with pytest.raises(ValueError, match="estimation method"):
        observation(
            over_under_market_handle_usd=10000.0,
            over_under_handle_basis="estimated",
        )


def test_divergence_checks_both_sides_of_totals_and_spreads():
    item = observation(
        over_handle_pct=80.0,
        under_handle_pct=20.0,
        over_ticket_pct=65.0,
        under_ticket_pct=35.0,
        home_spread_handle_pct=20.0,
        away_spread_handle_pct=80.0,
        home_spread_ticket_pct=35.0,
        away_spread_ticket_pct=65.0,
    )
    result = evaluate_sportsbook_market_intelligence([item], now=NOW)
    assert "under_handle_ticket_divergence" in result["signals"]
    assert "away_spread_handle_ticket_divergence" in result["signals"]
