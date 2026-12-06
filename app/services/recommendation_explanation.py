"""Build transparent recommendation reports from caller-supplied, sourced evidence."""

from collections import Counter

from app.schemas.explanation import RecommendationExplanationInput

COMMON_REQUIRED = {
    "player_usage",
    "opponent_defense",
    "offense_availability",
    "defense_availability",
    "league_context",
    "waiver_candidates",
    "waiver_activity",
    "schedule",
    "coaching_game_environment",
}
TYPE_REQUIRED = {
    "start_sit": {"lineup_fit", "game_script"},
    "waiver": {"roster_fit", "add_drop_value", "short_long_term_outlook"},
    "trade": {"roster_fit", "trade_value", "short_long_term_outlook"},
    "ranking": {"positional_competition", "role_stability"},
    "defense": {"pass_rush_matchup", "run_pass_defense_matchup"},
    "kicker": {"kicker_health", "scoring_environment", "special_teams_context"},
}


def build_recommendation_explanation(
    explanation: RecommendationExplanationInput,
) -> dict:
    """Return pros, cons, alternatives, provenance and a fail-closed coverage result.

    Unknowns are accepted only as explicit neutral evidence. The function never fetches
    data or upgrades projections/assumptions into verified facts.
    """
    required = set(COMMON_REQUIRED) | TYPE_REQUIRED[explanation.recommendation_type]
    if explanation.weather_relevant:
        required.add("weather")

    covered = {item.category for item in explanation.evidence}
    missing = sorted(required - covered)
    if not explanation.waiver_candidates_reviewed:
        missing.append("waiver_candidates_reviewed")
    if not explanation.waiver_activity_reviewed:
        missing.append("waiver_activity_reviewed")

    advantages = [
        item.model_dump(mode="json")
        for item in explanation.evidence
        if item.impact == "advantage"
    ]
    disadvantages = [
        item.model_dump(mode="json")
        for item in explanation.evidence
        if item.impact == "disadvantage"
    ]
    neutral = [
        item.model_dump(mode="json")
        for item in explanation.evidence
        if item.impact == "neutral"
    ]
    statuses = Counter(item.status for item in explanation.evidence)

    return {
        "recommendation_type": explanation.recommendation_type,
        "why": explanation.why,
        "advantages": advantages,
        "disadvantages_and_risks": disadvantages,
        "neutral_context_and_unknowns": neutral,
        "explicit_unknowns": [
            item for item in neutral if item["status"] == "unknown"
        ],
        "no_material_disadvantages_identified": (
            explanation.no_material_disadvantages_identified
        ),
        "disadvantage_absence_reason": explanation.disadvantage_absence_reason,
        "alternatives": [
            item.model_dump(mode="json") for item in explanation.alternatives
        ],
        "evidence_summary": {
            "verified": statuses["verified"],
            "projected": statuses["projected"],
            "assumption": statuses["assumption"],
            "unknown": statuses["unknown"],
        },
        "coverage": {
            "required_categories": sorted(required),
            "covered_categories": sorted(covered),
            "missing_categories": missing,
            "waiver_candidates_reviewed": explanation.waiver_candidates_reviewed,
            "waiver_activity_reviewed": explanation.waiver_activity_reviewed,
        },
        "decision_status": "ready_for_human_review" if not missing else "incomplete_evidence",
        "limitations": [
            "This report summarizes supplied evidence; it does not independently verify source truth.",
            "Verified facts require source provenance and retrieval timestamps.",
            "Live data freshness depends on connected providers and their latest successful refresh.",
            "Projections and assumptions are not facts; unknowns remain visible.",
        ],
    }
