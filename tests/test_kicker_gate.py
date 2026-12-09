from datetime import UTC, datetime, timedelta

import pytest

from app.services.decision_engine import evaluate_kicker_candidate
from app.services.kicker_gate import (
    KickerAvailabilityEvidence,
    KickerGateInput,
    KickerWeatherEvidence,
    OffensivePersonnelEvidence,
    OpponentKickerDefenseEvidence,
    evaluate_kicker_gate,
)
from app.services.market_environment import GameMarketEvidence

NOW = datetime(2026, 12, 8, 14, 0, tzinfo=UTC)
LOCK = NOW + timedelta(hours=2)
KICKOFF = NOW + timedelta(hours=3)


def kicker_decision(**overrides):
    values = {
        "kicker_id": "nfl:kicker-1",
        "team": "BUF",
        "opponent_team": "KC",
        "league_truth_verified": True,
        "roster_eligibility_verified": True,
        "lineup_lock_at": LOCK,
        "kickoff_at": KICKOFF,
        "weather": KickerWeatherEvidence(
            stadium="Highmark Stadium",
            forecast_for_kickoff_at=KICKOFF,
            indoor=False,
            wind_mph=8,
            gust_mph=12,
            precipitation_inches=0,
            temperature_f=60,
            source="synthetic-weather",
            source_record_id="weather-1",
            retrieved_at=NOW - timedelta(minutes=30),
            confidence=0.95,
        ),
        "kicker_availability": KickerAvailabilityEvidence(
            kicker_id="nfl:kicker-1",
            status="active",
            practice_status="full",
            game_designation="active",
            source="synthetic-injury-feed",
            source_record_id="kicker-status-1",
            retrieved_at=NOW - timedelta(minutes=20),
            confidence=0.95,
        ),
        "offensive_personnel": OffensivePersonnelEvidence(
            team="BUF",
            quarterback_status="active",
            quarterback_availability=1.0,
            offensive_line_availability=0.95,
            key_weapon_availability=0.95,
            source="synthetic-team-feed",
            source_record_id="personnel-1",
            retrieved_at=NOW - timedelta(hours=1),
            confidence=0.9,
        ),
        "opponent_defense": OpponentKickerDefenseEvidence(
            opponent_team="KC",
            field_goal_block_rate=0.02,
            red_zone_td_rate_allowed=0.48,
            field_goal_attempts_allowed_per_game=2.4,
            source="synthetic-defense-feed",
            source_record_id="opponent-1",
            retrieved_at=NOW - timedelta(hours=2),
            confidence=0.9,
        ),
        "market_evidence": GameMarketEvidence(
            game_id="synthetic-game-1",
            home_team="BUF",
            away_team="KC",
            sportsbook="Synthetic Sportsbook",
            source_record_id="market-1",
            retrieved_at=NOW - timedelta(minutes=30),
            kickoff_at=KICKOFF,
            game_total_points=48.5,
            home_spread=-3.5,
            home_implied_team_total=26.0,
            away_implied_team_total=22.5,
            confidence=0.9,
        ),
    }
    values.update(overrides)
    return KickerGateInput.model_validate(values)


def test_kicker_gate_passes_with_fresh_complete_evidence():
    result = evaluate_kicker_gate(kicker_decision(), now=NOW)

    assert result["status"] == "PASS"
    assert result["recommended_action"] == "eligible_for_ranking"
    assert result["stadium"] == "Highmark Stadium"
    assert result["weather"]["wind_mph"] == 8
    assert result["kicker_status"]["practice_status"] == "full"
    assert result["offensive_personnel"]["offensive_line_availability"] == 0.95
    assert result["market_context"]["game_total_points"] == 48.5
    assert result["market_context"]["team_implied_total_points"] == 26.0
    assert "sportsbook_market" in result["evidence_provenance"]


def test_kicker_gate_surfaces_high_wind_precipitation_and_cold_risk():
    current = kicker_decision(
        weather=KickerWeatherEvidence(
            stadium="Highmark Stadium",
            forecast_for_kickoff_at=KICKOFF,
            indoor=False,
            wind_mph=20,
            gust_mph=28,
            precipitation_inches=0.15,
            temperature_f=15,
            source="synthetic-weather",
            source_record_id="weather-risk-1",
            retrieved_at=NOW - timedelta(minutes=30),
            confidence=0.95,
        )
    )

    result = evaluate_kicker_gate(current, now=NOW)

    assert result["status"] == "CAUTION"
    assert {
        "wind_risk",
        "strong_gusts",
        "precipitation",
        "cold_temperature",
    }.issubset(result["risk_flags"])


def test_indoor_stadium_does_not_apply_outdoor_wind_or_precipitation_risk():
    current = kicker_decision(
        weather=KickerWeatherEvidence(
            stadium="Indoor Dome",
            forecast_for_kickoff_at=KICKOFF,
            indoor=True,
            wind_mph=35,
            gust_mph=50,
            precipitation_inches=1.0,
            temperature_f=5,
            source="synthetic-weather",
            source_record_id="weather-indoor-1",
            retrieved_at=NOW - timedelta(minutes=30),
            confidence=0.95,
        )
    )

    result = evaluate_kicker_gate(current, now=NOW)

    assert result["status"] == "PASS"
    assert "indoor_stadium_weather_exposure_reduced" in result["risk_flags"]
    assert "wind_risk" not in result["risk_flags"]
    assert "precipitation" not in result["risk_flags"]


def test_questionable_kicker_and_limited_practice_are_disclosed():
    current = kicker_decision(
        kicker_availability=KickerAvailabilityEvidence(
            kicker_id="nfl:kicker-1",
            status="questionable",
            practice_status="limited",
            game_designation="questionable",
            source="synthetic-injury-feed",
            source_record_id="kicker-status-questionable",
            retrieved_at=NOW - timedelta(minutes=20),
            confidence=0.8,
        )
    )

    result = evaluate_kicker_gate(current, now=NOW)

    assert result["status"] == "CAUTION"
    assert "kicker_availability_uncertain" in result["risk_flags"]
    assert "kicker_limited_or_unknown_practice" in result["risk_flags"]


def test_reduced_quarterback_line_and_weapon_availability_are_disclosed():
    current = kicker_decision(
        offensive_personnel=OffensivePersonnelEvidence(
            team="BUF",
            quarterback_status="questionable",
            quarterback_availability=0.6,
            offensive_line_availability=0.65,
            key_weapon_availability=0.5,
            source="synthetic-team-feed",
            source_record_id="personnel-risk-1",
            retrieved_at=NOW - timedelta(hours=1),
            confidence=0.85,
        )
    )

    result = evaluate_kicker_gate(current, now=NOW)

    assert result["status"] == "CAUTION"
    assert "quarterback_availability" in result["risk_flags"]
    assert "offensive_line_availability" in result["risk_flags"]
    assert "key_weapon_availability" in result["risk_flags"]


def test_opponent_block_rate_and_red_zone_defense_are_disclosed():
    current = kicker_decision(
        opponent_defense=OpponentKickerDefenseEvidence(
            opponent_team="KC",
            field_goal_block_rate=0.1,
            red_zone_td_rate_allowed=0.7,
            field_goal_attempts_allowed_per_game=1.5,
            source="synthetic-defense-feed",
            source_record_id="opponent-risk-1",
            retrieved_at=NOW - timedelta(hours=2),
            confidence=0.9,
        )
    )

    result = evaluate_kicker_gate(current, now=NOW)

    assert result["status"] == "CAUTION"
    assert "opponent_field_goal_block_rate" in result["risk_flags"]
    assert "opponent_red_zone_defense" in result["risk_flags"]


@pytest.mark.parametrize(
    ("field", "evidence", "message"),
    [
        (
            "weather",
            KickerWeatherEvidence(
                stadium="Highmark Stadium",
                forecast_for_kickoff_at=KICKOFF,
                indoor=False,
                wind_mph=8,
                gust_mph=12,
                precipitation_inches=0,
                temperature_f=60,
                source="synthetic-weather",
                source_record_id="weather-stale",
                retrieved_at=NOW - timedelta(hours=3),
                confidence=0.9,
            ),
            "stadium weather evidence is stale",
        ),
        (
            "kicker_availability",
            KickerAvailabilityEvidence(
                kicker_id="nfl:kicker-1",
                status="active",
                practice_status="full",
                game_designation="active",
                source="synthetic-injury-feed",
                source_record_id="kicker-stale",
                retrieved_at=NOW - timedelta(hours=3),
                confidence=0.9,
            ),
            "kicker health and practice evidence is stale",
        ),
        (
            "offensive_personnel",
            OffensivePersonnelEvidence(
                team="BUF",
                quarterback_status="active",
                quarterback_availability=1,
                offensive_line_availability=1,
                key_weapon_availability=1,
                source="synthetic-team-feed",
                source_record_id="personnel-stale",
                retrieved_at=NOW - timedelta(hours=5),
                confidence=0.9,
            ),
            "offensive personnel evidence is stale",
        ),
        (
            "opponent_defense",
            OpponentKickerDefenseEvidence(
                opponent_team="KC",
                field_goal_block_rate=0.02,
                red_zone_td_rate_allowed=0.48,
                field_goal_attempts_allowed_per_game=2.4,
                source="synthetic-defense-feed",
                source_record_id="opponent-stale",
                retrieved_at=NOW - timedelta(hours=13),
                confidence=0.9,
            ),
            "opponent defense evidence is stale",
        ),
    ],
)
def test_stale_kicker_evidence_blocks_ranking(field, evidence, message):
    current = kicker_decision(**{field: evidence})

    result = evaluate_kicker_gate(current, now=NOW)

    assert result["status"] == "BLOCK"
    assert any(message in item for item in result["blockers"])


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("league_truth_verified", False, "verified league truth"),
        ("roster_eligibility_verified", False, "server-verified kicker roster eligibility"),
    ],
)
def test_kicker_gate_blocks_unverified_league_or_roster(field, value, message):
    result = evaluate_kicker_gate(kicker_decision(**{field: value}), now=NOW)

    assert result["status"] == "BLOCK"
    assert any(message in item for item in result["blockers"])


@pytest.mark.parametrize(
    ("status", "designation", "expected"),
    [
        ("out", "out", "kicker is ruled out"),
        ("doubtful", "doubtful", "kicker has a doubtful game status"),
    ],
)
def test_unavailable_kicker_blocks_ranking(status, designation, expected):
    current = kicker_decision(
        kicker_availability=KickerAvailabilityEvidence(
            kicker_id="nfl:kicker-1",
            status=status,
            practice_status="did_not_practice",
            game_designation=designation,
            source="synthetic-injury-feed",
            source_record_id="kicker-unavailable",
            retrieved_at=NOW - timedelta(minutes=20),
            confidence=0.95,
        )
    )

    result = evaluate_kicker_gate(current, now=NOW)

    assert result["status"] == "BLOCK"
    assert expected in result["blockers"]


def test_weather_must_match_exact_kickoff_and_stadium():
    with pytest.raises(ValueError, match="exact kickoff"):
        kicker_decision(
            weather=KickerWeatherEvidence(
                stadium="Highmark Stadium",
                forecast_for_kickoff_at=KICKOFF - timedelta(hours=1),
                indoor=False,
                wind_mph=8,
                gust_mph=12,
                precipitation_inches=0,
                temperature_f=60,
                source="synthetic-weather",
                source_record_id="wrong-kickoff",
                retrieved_at=NOW - timedelta(minutes=30),
                confidence=0.95,
            )
        )


def test_kicker_gate_requires_pre_lock_analysis():
    result = evaluate_kicker_gate(kicker_decision(), now=LOCK)

    assert result["status"] == "BLOCK"
    assert "kicker analysis must be completed before lineup lock" in result["blockers"]


def test_primary_decision_engine_exposes_kicker_pre_finalization_gate():
    result = evaluate_kicker_candidate(kicker_decision().model_dump(mode="python"), now=NOW)

    assert result["gate"] == "kicker_pre_finalization"
    assert result["status"] == "PASS"
    assert "weather" in result["evidence_provenance"]



def test_low_market_implied_team_total_is_integrated_as_kicker_risk():
    low_total = GameMarketEvidence(
        game_id="synthetic-game-low-total",
        home_team="BUF",
        away_team="KC",
        sportsbook="Synthetic Sportsbook",
        source_record_id="market-low-total",
        retrieved_at=NOW - timedelta(minutes=30),
        kickoff_at=KICKOFF,
        game_total_points=39.5,
        home_spread=7.5,
        home_implied_team_total=16.0,
        away_implied_team_total=23.5,
        confidence=0.9,
    )
    result = evaluate_kicker_gate(
        kicker_decision(market_evidence=low_total), now=NOW
    )

    assert result["status"] == "CAUTION"
    assert "market_low_own_team_implied_total" in result["risk_flags"]
    assert "market_low_game_total" in result["risk_flags"]


def test_stale_sportsbook_market_context_blocks_kicker_ranking():
    stale_market = GameMarketEvidence(
        game_id="synthetic-game-stale-market",
        home_team="BUF",
        away_team="KC",
        sportsbook="Synthetic Sportsbook",
        source_record_id="market-stale",
        retrieved_at=NOW - timedelta(hours=7),
        kickoff_at=KICKOFF,
        game_total_points=48.5,
        home_spread=-3.5,
        home_implied_team_total=26.0,
        away_implied_team_total=22.5,
        confidence=0.9,
    )
    result = evaluate_kicker_gate(
        kicker_decision(market_evidence=stale_market), now=NOW
    )

    assert result["status"] == "BLOCK"
    assert any("sportsbook market evidence is stale" in item for item in result["blockers"])


def test_sportsbook_market_must_match_exact_game_and_kickoff():
    with pytest.raises(ValueError, match="exact game"):
        kicker_decision(
            market_evidence=GameMarketEvidence(
                game_id="wrong-game",
                home_team="BUF",
                away_team="NYJ",
                sportsbook="Synthetic Sportsbook",
                source_record_id="market-wrong-game",
                retrieved_at=NOW - timedelta(minutes=30),
                kickoff_at=KICKOFF,
                game_total_points=44.0,
                home_spread=-3.0,
                home_implied_team_total=23.5,
                away_implied_team_total=20.5,
                confidence=0.9,
            )
        )
