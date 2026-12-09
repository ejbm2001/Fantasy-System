from datetime import UTC, datetime, timedelta

import pytest

from app.services.decision_engine import evaluate_dst_candidate
from app.services.dst_gate import (
    DSTGateInput,
    DSTPerformanceEvidence,
    DSTPersonnelEvidence,
    DSTWeatherEvidence,
    OpponentOffenseEvidence,
    evaluate_dst_gate,
)
from app.services.market_environment import GameMarketEvidence

NOW = datetime(2026, 12, 8, 15, 0, tzinfo=UTC)
KICKOFF = NOW + timedelta(hours=3)


def dst_decision(**overrides):
    values = {
        "game_id": "synthetic-buf-kc",
        "team": "BUF",
        "opponent_team": "KC",
        "kickoff_at": KICKOFF,
        "league_truth_verified": True,
        "roster_eligibility_verified": True,
        "performance": DSTPerformanceEvidence(
            team="BUF",
            pressure_rate=0.31,
            sack_rate=0.085,
            turnover_rate=0.14,
            source="synthetic-defense-feed",
            source_record_id="buf-defense-1",
            retrieved_at=NOW - timedelta(hours=2),
            confidence=0.9,
        ),
        "opponent_offense": OpponentOffenseEvidence(
            opponent_team="KC",
            quarterback_status="active",
            offensive_line_availability=0.85,
            sacks_allowed_rate=0.075,
            turnover_rate=0.12,
            source="synthetic-offense-feed",
            source_record_id="kc-offense-1",
            retrieved_at=NOW - timedelta(hours=1),
            confidence=0.9,
        ),
        "defensive_personnel": DSTPersonnelEvidence(
            team="BUF",
            defensive_starter_availability=0.92,
            injured_or_unavailable_starters=1,
            source="synthetic-injury-feed",
            source_record_id="buf-personnel-1",
            retrieved_at=NOW - timedelta(hours=1),
            confidence=0.9,
        ),
        "weather": DSTWeatherEvidence(
            game_id="synthetic-buf-kc",
            team="BUF",
            opponent_team="KC",
            kickoff_at=KICKOFF,
            indoor=False,
            wind_mph=8,
            gust_mph=12,
            precipitation_inches=0,
            temperature_f=55,
            source="synthetic-weather-feed",
            source_record_id="buf-weather-1",
            retrieved_at=NOW - timedelta(minutes=30),
            confidence=0.95,
        ),
        "market": GameMarketEvidence(
            game_id="synthetic-buf-kc",
            home_team="BUF",
            away_team="KC",
            sportsbook="Synthetic Sportsbook",
            source_record_id="buf-market-1",
            retrieved_at=NOW - timedelta(minutes=30),
            kickoff_at=KICKOFF,
            game_total_points=44.5,
            home_spread=-3.5,
            home_implied_team_total=24.0,
            away_implied_team_total=20.5,
            confidence=0.9,
        ),
    }
    values.update(overrides)
    return DSTGateInput.model_validate(values)


def test_dst_gate_passes_complete_fresh_evidence_and_exposes_market_context():
    result = evaluate_dst_gate(dst_decision(), now=NOW)

    assert result["gate"] == "dst_pre_ranking"
    assert result["status"] == "PASS"
    assert result["recommended_action"] == "eligible_for_ranking"
    assert result["defensive_performance"]["pressure_rate"] == 0.31
    assert result["opponent_offense"]["quarterback_status"] == "active"
    assert result["market_context"]["opponent_implied_total_points"] == 20.5
    assert "sportsbook_market" in result["evidence_provenance"]
    assert "not a projection" in " ".join(result["limitations"])


def test_dst_gate_surfaces_questionable_quarterback_and_weather_risks():
    offense = dst_decision().opponent_offense.model_copy(
        update={"quarterback_status": "questionable"}
    )
    weather = dst_decision().weather.model_copy(
        update={"wind_mph": 22, "gust_mph": 29, "precipitation_inches": 0.15}
    )
    result = evaluate_dst_gate(
        dst_decision(opponent_offense=offense, weather=weather), now=NOW
    )

    assert result["status"] == "CAUTION"
    assert "opponent quarterback availability is uncertain" in result["warnings"]
    assert any("wind or gusts" in item for item in result["warnings"])
    assert any("precipitation" in item for item in result["warnings"])


def test_dst_gate_blocks_unknown_or_unavailable_quarterback_status():
    offense = dst_decision().opponent_offense.model_copy(
        update={"quarterback_status": "unknown"}
    )
    result = evaluate_dst_gate(dst_decision(opponent_offense=offense), now=NOW)

    assert result["status"] == "BLOCK"
    assert result["recommended_action"] == "do_not_rank"
    assert any("quarterback status is unknown" in item for item in result["blockers"])


@pytest.mark.parametrize(
    ("field", "age", "message"),
    [
        ("performance", timedelta(hours=25), "D/ST performance evidence is stale"),
        ("opponent_offense", timedelta(hours=5), "opponent offense evidence is stale"),
        ("defensive_personnel", timedelta(hours=5), "defensive personnel evidence is stale"),
        ("weather", timedelta(hours=3), "stadium weather evidence is stale"),
    ],
)
def test_dst_gate_blocks_stale_required_evidence(field, age, message):
    current = dst_decision()
    stale = getattr(current, field).model_copy(
        update={"retrieved_at": NOW - age}
    )
    with pytest.raises(ValueError, match=message):
        evaluate_dst_gate(dst_decision(**{field: stale}), now=NOW)


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("league_truth_verified", False, "verified league truth"),
        ("roster_eligibility_verified", False, "server-verified D/ST roster eligibility"),
    ],
)
def test_dst_gate_requires_verified_league_and_roster(field, value, message):
    with pytest.raises(ValueError, match=message):
        evaluate_dst_gate(dst_decision(**{field: value}), now=NOW)


def test_dst_gate_rejects_mismatched_teams_game_and_kickoff():
    with pytest.raises(ValueError, match="D/ST team"):
        dst_decision(performance=dst_decision().performance.model_copy(update={"team": "NYJ"}))
    with pytest.raises(ValueError, match="opponent offense"):
        dst_decision(
            opponent_offense=dst_decision().opponent_offense.model_copy(
                update={"opponent_team": "NYJ"}
            )
        )
    with pytest.raises(ValueError, match="exact kickoff"):
        dst_decision(
            weather=dst_decision().weather.model_copy(
                update={"kickoff_at": KICKOFF + timedelta(minutes=1)}
            )
        )
    with pytest.raises(ValueError, match="exact game and kickoff"):
        evaluate_dst_gate(
            dst_decision(
                market=dst_decision().market.model_copy(
                    update={"kickoff_at": KICKOFF + timedelta(minutes=1)}
                )
            ),
            now=NOW,
        )


def test_dst_gate_rejects_analysis_after_kickoff_and_naive_clock():
    with pytest.raises(ValueError, match="before kickoff"):
        evaluate_dst_gate(dst_decision(), now=KICKOFF)
    with pytest.raises(ValueError, match="timezone"):
        evaluate_dst_gate(dst_decision(), now=datetime(2026, 12, 8, 15, 0))


def test_primary_decision_engine_routes_dst_evidence_gate():
    result = evaluate_dst_candidate(dst_decision().model_dump(mode="python"), now=NOW)

    assert result["gate"] == "dst_pre_ranking"
    assert result["status"] == "PASS"
