from datetime import UTC, datetime, timedelta  # noqa: I001

import pytest

from app.schemas.explanation import RecommendationExplanationInput
from app.services.recommendation_explanation import build_recommendation_explanation


COMMON = {
    "player_usage",
    "opponent_defense",
    "offense_availability",
    "defense_availability",
    "league_context",
    "waiver_candidates",
    "waiver_activity",
    "schedule",
    "coaching_game_environment",
    "weather",
}


def explanation_payload(kind="start_sit"):
    categories = set(COMMON)
    categories |= (
        {"lineup_fit", "game_script"}
        if kind == "start_sit"
        else {"roster_fit", "add_drop_value", "short_long_term_outlook"}
    )
    evidence = []
    retrieved_at = datetime.now(UTC).isoformat()
    for category in sorted(categories):
        item = {
            "category": category,
            "finding": f"Evidence finding for {category}.",
            "impact": "advantage",
            "status": "projected",
            "confidence": 0.8,
            "source": f"test-source:{category}",
            "retrieved_at": retrieved_at,
        }
        if category == "opponent_defense":
            item["impact"] = "disadvantage"
        if category == "defense_availability":
            item["impact"] = "neutral"
            item["status"] = "unknown"
        if category == "league_context":
            item.update(
                {
                    "status": "verified",
                    "source": "Authenticated league snapshot",
                    "retrieved_at": retrieved_at,
                }
            )
        evidence.append(item)
    return {
        "recommendation_type": kind,
        "why": "The role, matchup and roster fit support this recommendation.",
        "evidence": evidence,
        "alternatives": [
            {
                "label": "Alternative player",
                "rationale": "A lower-upside but viable fallback.",
                "advantages": ["More stable floor"],
                "disadvantages": ["Lower ceiling"],
            }
        ],
        "weather_relevant": True,
        "waiver_candidates_reviewed": True,
        "waiver_activity_reviewed": True,
    }


def test_start_sit_explanation_has_balanced_pros_cons_unknowns_and_alternatives():
    payload = RecommendationExplanationInput.model_validate(explanation_payload())
    report = build_recommendation_explanation(payload)

    assert report["decision_status"] == "ready_for_human_review"
    assert report["advantages"]
    assert report["disadvantages_and_risks"]
    assert report["explicit_unknowns"][0]["category"] == "defense_availability"
    assert report["alternatives"][0]["label"] == "Alternative player"
    assert report["evidence_summary"]["verified"] == 1
    assert report["evidence_summary"]["unknown"] == 1


def test_missing_factor_or_waiver_review_fails_closed():
    raw = explanation_payload()
    raw["evidence"] = [item for item in raw["evidence"] if item["category"] != "weather"]
    raw["waiver_activity_reviewed"] = False
    report = build_recommendation_explanation(RecommendationExplanationInput.model_validate(raw))

    assert report["decision_status"] == "incomplete_evidence"
    assert "weather" in report["coverage"]["missing_categories"]
    assert "waiver_activity_reviewed" in report["coverage"]["missing_categories"]


def test_waiver_decisions_require_roster_and_add_drop_value_factors():
    payload = RecommendationExplanationInput.model_validate(explanation_payload("waiver"))
    report = build_recommendation_explanation(payload)
    assert report["decision_status"] == "ready_for_human_review"
    assert "roster_fit" in report["coverage"]["required_categories"]
    assert "add_drop_value" in report["coverage"]["required_categories"]
    assert "short_long_term_outlook" in report["coverage"]["required_categories"]


def test_verified_evidence_requires_source_and_timestamp():
    raw = explanation_payload()
    for item in raw["evidence"]:
        if item["category"] == "league_context":
            item.pop("source")
            item.pop("retrieved_at")
    with pytest.raises(ValueError, match="source and retrieval timestamp"):
        RecommendationExplanationInput.model_validate(raw)


def test_unknown_evidence_cannot_be_presented_as_an_advantage():
    raw = explanation_payload()
    for item in raw["evidence"]:
        if item["category"] == "defense_availability":
            item["impact"] = "advantage"
    with pytest.raises(ValueError, match="unknown evidence must have neutral impact"):
        RecommendationExplanationInput.model_validate(raw)


def test_no_disadvantages_requires_an_explicit_reason():
    raw = explanation_payload()
    for item in raw["evidence"]:
        if item["impact"] == "disadvantage":
            item["impact"] = "neutral"
    with pytest.raises(
        ValueError,
        match="disadvantage evidence or explicitly explain",
    ):
        RecommendationExplanationInput.model_validate(raw)

    raw["no_material_disadvantages_identified"] = True
    raw["disadvantage_absence_reason"] = (
        "No material downside was found after reviewing the required factors."
    )
    payload = RecommendationExplanationInput.model_validate(raw)
    report = build_recommendation_explanation(payload)
    assert report["no_material_disadvantages_identified"] is True


def test_stale_weather_evidence_blocks_ready_status():
    raw = explanation_payload()
    checked_at = datetime.now(UTC)
    for item in raw["evidence"]:
        if item["category"] == "weather":
            item["retrieved_at"] = (checked_at - timedelta(hours=4)).isoformat()
    payload = RecommendationExplanationInput.model_validate(raw)
    report = build_recommendation_explanation(payload, now=checked_at)
    assert report["decision_status"] == "incomplete_evidence"
    assert "weather" in report["coverage"]["stale_categories"]


def test_recommendation_requires_at_least_one_evidence_backed_advantage():
    raw = explanation_payload()
    for item in raw["evidence"]:
        if item["impact"] == "advantage":
            item["impact"] = "neutral"
    with pytest.raises(ValueError, match="at least one evidence-backed advantage"):
        RecommendationExplanationInput.model_validate(raw)


def test_kicker_weather_is_mandatory_even_when_weather_relevance_is_disabled():
    raw = explanation_payload()
    raw["recommendation_type"] = "kicker"
    raw["weather_relevant"] = False
    raw["evidence"] = [item for item in raw["evidence"] if item["category"] != "weather"]
    for category in (
        "kicker_health",
        "quarterback_availability",
        "offensive_line_availability",
        "key_scoring_weapons_availability",
        "opponent_defensive_context",
        "scoring_environment",
        "special_teams_context",
    ):
        raw["evidence"].append(
            {
                "category": category,
                "finding": f"Evidence finding for {category}.",
                "impact": "advantage" if category == "kicker_health" else "neutral",
                "status": "verified",
                "source": f"test-source:{category}",
                "retrieved_at": datetime.now(UTC).isoformat(),
            }
        )

    report = build_recommendation_explanation(RecommendationExplanationInput.model_validate(raw))

    assert report["decision_status"] == "incomplete_evidence"
    assert "weather" in report["coverage"]["required_categories"]
    assert "weather" in report["coverage"]["missing_categories"]


def test_kicker_unknown_weather_does_not_satisfy_mandatory_weather_gate():
    raw = explanation_payload()
    raw["recommendation_type"] = "kicker"
    for category in (
        "kicker_health",
        "quarterback_availability",
        "offensive_line_availability",
        "key_scoring_weapons_availability",
        "opponent_defensive_context",
        "scoring_environment",
        "special_teams_context",
    ):
        raw["evidence"].append(
            {
                "category": category,
                "finding": f"Evidence finding for {category}.",
                "impact": "advantage" if category == "kicker_health" else "neutral",
                "status": "verified",
                "source": f"test-source:{category}",
                "retrieved_at": datetime.now(UTC).isoformat(),
            }
        )
    for item in raw["evidence"]:
        if item["category"] == "weather":
            item["status"] = "unknown"
            item["impact"] = "neutral"
            item.pop("source", None)
            item.pop("retrieved_at", None)

    report = build_recommendation_explanation(RecommendationExplanationInput.model_validate(raw))

    assert report["decision_status"] == "incomplete_evidence"
    assert "weather" in report["coverage"]["unverified_categories"]


def test_kicker_unknown_health_or_availability_does_not_pass_gate():
    raw = explanation_payload()
    raw["recommendation_type"] = "kicker"
    for category in (
        "kicker_health",
        "quarterback_availability",
        "offensive_line_availability",
        "key_scoring_weapons_availability",
        "opponent_defensive_context",
        "scoring_environment",
        "special_teams_context",
    ):
        raw["evidence"].append(
            {
                "category": category,
                "finding": f"Evidence finding for {category}.",
                "impact": "advantage" if category == "kicker_health" else "neutral",
                "status": "verified",
                "source": f"test-source:{category}",
                "retrieved_at": datetime.now(UTC).isoformat(),
            }
        )
    for item in raw["evidence"]:
        if item["category"] in {"kicker_health", "offense_availability", "defense_availability"}:
            item["status"] = "unknown"
            item["impact"] = "neutral"
            item.pop("source", None)
            item.pop("retrieved_at", None)

    report = build_recommendation_explanation(RecommendationExplanationInput.model_validate(raw))

    assert report["decision_status"] == "incomplete_evidence"
    assert {"kicker_health", "offense_availability", "defense_availability"}.issubset(
        report["coverage"]["unverified_categories"]
    )


def test_kicker_passes_when_weather_health_and_team_availability_are_current():
    raw = explanation_payload()
    raw["recommendation_type"] = "kicker"
    for category in (
        "kicker_health",
        "quarterback_availability",
        "offensive_line_availability",
        "key_scoring_weapons_availability",
        "opponent_defensive_context",
        "scoring_environment",
        "special_teams_context",
    ):
        raw["evidence"].append(
            {
                "category": category,
                "finding": f"Evidence finding for {category}.",
                "impact": "advantage" if category == "kicker_health" else "neutral",
                "status": "verified",
                "source": f"test-source:{category}",
                "retrieved_at": datetime.now(UTC).isoformat(),
            }
        )
    for item in raw["evidence"]:
        if item["category"] in {"offense_availability", "defense_availability"}:
            item["status"] = "verified"
            item["source"] = f"test-source:{item['category']}"
            item["retrieved_at"] = datetime.now(UTC).isoformat()

    report = build_recommendation_explanation(RecommendationExplanationInput.model_validate(raw))

    assert report["decision_status"] == "ready_for_human_review"
    assert report["coverage"]["unverified_categories"] == []


def test_kicker_recommendation_requires_quarterback_ol_weapons_and_opponent_context():
    raw = explanation_payload()
    raw["recommendation_type"] = "kicker"
    required = {
        "kicker_health",
        "quarterback_availability",
        "offensive_line_availability",
        "key_scoring_weapons_availability",
        "opponent_defensive_context",
        "scoring_environment",
        "special_teams_context",
    }
    for category in sorted(required):
        raw["evidence"].append(
            {
                "category": category,
                "finding": f"Evidence finding for {category}.",
                "impact": "advantage" if category == "kicker_health" else "neutral",
                "status": "verified",
                "source": f"test-source:{category}",
                "retrieved_at": datetime.now(UTC).isoformat(),
            }
        )
    raw["evidence"] = [
        item for item in raw["evidence"] if item["category"] != "offensive_line_availability"
    ]

    report = build_recommendation_explanation(RecommendationExplanationInput.model_validate(raw))

    assert report["decision_status"] == "incomplete_evidence"
    assert "offensive_line_availability" in report["coverage"]["missing_categories"]

@pytest.mark.parametrize(
    "missing_category",
    [
        "kicker_health",
        "quarterback_availability",
        "offensive_line_availability",
        "key_scoring_weapons_availability",
        "opponent_defensive_context",
        "scoring_environment",
        "special_teams_context",
    ],
)
def test_each_kicker_context_category_is_mandatory(missing_category):
    raw = explanation_payload()
    raw["recommendation_type"] = "kicker"
    required = {
        "kicker_health",
        "quarterback_availability",
        "offensive_line_availability",
        "key_scoring_weapons_availability",
        "opponent_defensive_context",
        "scoring_environment",
        "special_teams_context",
    }
    for category in sorted(required):
        raw["evidence"].append(
            {
                "category": category,
                "finding": f"Evidence finding for {category}.",
                "impact": "advantage" if category == "kicker_health" else "neutral",
                "status": "verified",
                "source": f"test-source:{category}",
                "retrieved_at": datetime.now(UTC).isoformat(),
            }
        )
    raw["evidence"] = [
        item for item in raw["evidence"] if item["category"] != missing_category
    ]

    report = build_recommendation_explanation(RecommendationExplanationInput.model_validate(raw))

    assert report["decision_status"] == "incomplete_evidence"
    assert missing_category in report["coverage"]["missing_categories"]

