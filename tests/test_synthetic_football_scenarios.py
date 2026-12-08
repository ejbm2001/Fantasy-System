"""Acceptance tests using synthetic football context, never live NFL evidence."""

from app.schemas.explanation import RecommendationExplanationInput
from app.services.playoff_strategy import build_playoff_week_plan
from app.services.recommendation_explanation import build_recommendation_explanation
from tests.fixtures.football_scenarios import (
    SYNTHETIC_FOOTBALL_CONTEXT,
    SYNTHETIC_LEAGUES,
    SYNTHETIC_NOW,
    explanation_payload,
)


def report(payload):
    parsed = RecommendationExplanationInput.model_validate(payload)
    return build_recommendation_explanation(parsed, now=SYNTHETIC_NOW)


def test_synthetic_league_profiles_keep_scoring_rosters_and_playoff_paths_separate():
    return_league = SYNTHETIC_LEAGUES["return_of_masters"]
    house_league = SYNTHETIC_LEAGUES["house_of_pain"]

    assert return_league["scoring"]["format"] == "ppr"
    assert house_league["scoring"]["format"] == "half_ppr"
    assert return_league["roster"] != house_league["roster"]
    assert return_league["playoffs"]["bye_weeks"] == [15]
    assert house_league["playoffs"]["bye_weeks"] == []

    return_plan = build_playoff_week_plan(
        return_league["playoffs"]["weeks"],
        bye_weeks=return_league["playoffs"]["bye_weeks"],
    )
    house_plan = build_playoff_week_plan(
        house_league["playoffs"]["weeks"],
        bye_weeks=house_league["playoffs"]["bye_weeks"],
    )
    assert next(item for item in return_plan if item["week"] == 16)["role"] == "must_win"
    assert next(item for item in house_plan if item["week"] == 15)["role"] == "must_win"


def test_backup_opportunity_scenario_keeps_risk_and_unknowns_visible():
    context = SYNTHETIC_FOOTBALL_CONTEXT["backup_after_starter_inactive"]
    payload = explanation_payload(
        "start_sit",
        overrides={
            "player_usage": {
                "finding": (
                    f"Backup synthetic snap share {context['snap_share_pct']}%, "
                    f"route participation {context['route_participation_pct']}%, "
                    f"{context['targets']} targets and {context['carries']} carries."
                ),
                "impact": "advantage",
                "status": "projected",
            },
            "offense_availability": {
                "finding": "Starter is OUT; one offensive-line starter is questionable.",
                "impact": "disadvantage",
                "status": "verified",
            },
            "defense_availability": {
                "finding": "Opponent secondary availability is not confirmed.",
                "status": "unknown",
            },
        },
    )

    result = report(payload)

    assert result["decision_status"] == "ready_for_human_review"
    assert any("snap share" in item["finding"] for item in result["advantages"])
    assert any("questionable" in item["finding"] for item in result["disadvantages_and_risks"])
    assert any(item["category"] == "defense_availability" for item in result["explicit_unknowns"])


def test_kicker_scenario_requires_weather_health_and_special_teams_context():
    context = SYNTHETIC_FOOTBALL_CONTEXT["kicker_outdoor_wind"]
    payload = explanation_payload(
        "kicker",
        overrides={
            "weather": {
                "finding": (
                    f"Outdoor synthetic conditions: wind {context['wind_mph']} mph, "
                    f"gusts {context['gust_mph']} mph, {context['precipitation']}."
                )
            },
            "kicker_health": {
                "finding": context["kicker_status"],
                "status": "verified",
            },
            "offense_availability": {
                "finding": "Synthetic kicker offense availability reviewed.",
                "status": "verified",
            },
            "defense_availability": {
                "finding": "Synthetic opponent defensive availability reviewed.",
                "status": "verified",
                "impact": "neutral",
                "source": "synthetic-fixture:defense_availability",
                "retrieved_at": SYNTHETIC_NOW.isoformat(),
            },
            "quarterback_availability": {
                "finding": context["quarterback_status"],
                "status": "verified",
            },
            "offensive_line_availability": {
                "finding": context["offensive_line_status"],
                "status": "verified",
            },
            "key_scoring_weapons_availability": {
                "finding": context["scoring_weapon_status"],
                "status": "verified",
            },
            "opponent_defensive_context": {
                "finding": "Synthetic opponent defensive matchup reviewed.",
                "status": "projected",
            },
            "scoring_environment": {
                "finding": "Synthetic offense has a mixed scoring outlook.",
                "impact": "disadvantage",
            },
            "special_teams_context": {
                "finding": "Synthetic special-teams conditions reviewed.",
            },
        },
    )

    result = report(payload)
    assert result["decision_status"] == "ready_for_human_review"
    assert "weather" in result["coverage"]["required_categories"]
    assert "kicker_health" in result["coverage"]["required_categories"]

    payload["evidence"] = [item for item in payload["evidence"] if item["category"] != "weather"]
    blocked = report(payload)
    assert blocked["decision_status"] == "incomplete_evidence"
    assert "weather" in blocked["coverage"]["missing_categories"]


def test_defense_scenario_requires_both_pass_rush_and_run_pass_matchups():
    context = SYNTHETIC_FOOTBALL_CONTEXT["defense_pressure_matchup"]
    payload = explanation_payload(
        "defense",
        overrides={
            "pass_rush_matchup": {
                "finding": (
                    f"Opponent allows {context['sacks_allowed_per_game']} sacks per game; "
                    f"pressure rate {context['pressure_rate_pct']}%."
                )
            },
            "run_pass_defense_matchup": {
                "finding": "Synthetic opponent has a below-average red-zone defense.",
            },
        },
    )

    assert report(payload)["decision_status"] == "ready_for_human_review"
    payload["evidence"] = [
        item for item in payload["evidence"] if item["category"] != "pass_rush_matchup"
    ]
    blocked = report(payload)
    assert blocked["decision_status"] == "incomplete_evidence"
    assert "pass_rush_matchup" in blocked["coverage"]["missing_categories"]


def test_waiver_scenario_requires_roster_fit_add_drop_and_horizon_evidence():
    context = SYNTHETIC_FOOTBALL_CONTEXT["waiver_candidate"]
    payload = explanation_payload(
        "waiver",
        overrides={
            "roster_fit": {
                "finding": f"Suggested drop: {context['suggested_drop']}.",
            },
            "add_drop_value": {
                "finding": (
                    f"Claim priority {context['acquisition_priority']}; acquisition "
                    f"likelihood {context['acquisition_probability']}."
                ),
                "impact": "advantage",
            },
            "short_long_term_outlook": {
                "finding": (
                    f"{context['intent']} move: {context['short_horizon_weeks']} week "
                    f"short horizon, {context['long_horizon_weeks']} week long horizon."
                ),
            },
        },
    )

    result = report(payload)
    assert result["decision_status"] == "ready_for_human_review"
    assert "roster_fit" in result["coverage"]["required_categories"]
    assert "add_drop_value" in result["coverage"]["required_categories"]
    assert "short_long_term_outlook" in result["coverage"]["required_categories"]


def test_low_probability_contingency_remains_an_explicit_assumption():
    payload = explanation_payload(
        "start_sit",
        overrides={
            "offense_availability": {
                "finding": (
                    "Low-probability contingency: the inactive starter could be "
                    "cleared late; do not treat the backup workload as guaranteed."
                ),
                "impact": "neutral",
                "status": "assumption",
                "confidence": 0.28,
            },
            "player_usage": {
                "finding": "Backup role projection is conditional on starter remaining inactive.",
                "confidence": 0.68,
            },
        },
    )
    payload["alternatives"][0]["rationale"] = (
        "Retain the healthy alternative if the starter is unexpectedly activated."
    )

    result = report(payload)

    assert result["decision_status"] == "ready_for_human_review"
    assert result["evidence_summary"]["assumption"] == 1
    contingency = next(
        item
        for item in result["neutral_context_and_unknowns"]
        if item["category"] == "offense_availability"
    )
    assert contingency["status"] == "assumption"
    assert contingency["confidence"] == 0.28
    assert "could be cleared late" in contingency["finding"]
    assert "unexpectedly activated" in result["alternatives"][0]["rationale"]


def test_stale_offensive_availability_blocks_synthetic_recommendation():
    payload = explanation_payload(
        "start_sit",
        overrides={
            "offense_availability": {
                "finding": "Synthetic availability report is older than the freshness limit.",
                "status": "verified",
                "retrieved_at": SYNTHETIC_NOW.replace(hour=14, minute=29).isoformat(),
            }
        },
    )

    result = report(payload)

    assert result["decision_status"] == "incomplete_evidence"
    assert "offense_availability" in result["coverage"]["stale_categories"]

