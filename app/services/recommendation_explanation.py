"""Build transparent recommendation reports from caller-supplied, sourced evidence."""

from collections import Counter
from datetime import UTC, datetime, timedelta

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
    "kicker": {
        "kicker_health",
        "quarterback_availability",
        "offensive_line_availability",
        "key_scoring_weapons_availability",
        "opponent_defensive_context",
        "scoring_environment",
        "special_teams_context",
    },
}
FRESHNESS_LIMITS = {
    "weather": timedelta(hours=2),
    "offense_availability": timedelta(minutes=30),
    "defense_availability": timedelta(minutes=30),
    "kicker_health": timedelta(minutes=30),
    "quarterback_availability": timedelta(minutes=30),
    "offensive_line_availability": timedelta(minutes=30),
    "key_scoring_weapons_availability": timedelta(minutes=30),
    "opponent_defensive_context": timedelta(minutes=30),
    "waiver_candidates": timedelta(minutes=15),
    "waiver_activity": timedelta(minutes=15),
    "league_context": timedelta(days=7),
    "schedule": timedelta(days=7),
}


def build_recommendation_explanation(
    explanation: RecommendationExplanationInput,
    *,
    now: datetime | None = None,
) -> dict:
    """Return pros, cons, alternatives, provenance and fail-closed coverage.

    Unknowns are accepted only as explicit neutral evidence. Non-unknown evidence
    must identify its source and retrieval time. Stale or future-dated evidence
    prevents the report from being marked ready.
    """
    checked_at = now or datetime.now(UTC)
    if checked_at.tzinfo is None or checked_at.utcoffset() is None:
        raise ValueError("now must include a timezone")
    checked_at = checked_at.astimezone(UTC)

    required = set(COMMON_REQUIRED) | TYPE_REQUIRED[explanation.recommendation_type]
    # Kicker decisions always require stadium weather; callers cannot disable this gate.
    if explanation.weather_relevant or explanation.recommendation_type.value == "kicker":
        required.add("weather")

    covered = {item.category for item in explanation.evidence}
    missing = sorted(required - covered)
    required_statuses = (
        {
            "weather": {"verified", "projected"},
            "kicker_health": {"verified"},
            "offense_availability": {"verified"},
            "defense_availability": {"verified"},
            "quarterback_availability": {"verified"},
            "offensive_line_availability": {"verified"},
            "key_scoring_weapons_availability": {"verified"},
            "opponent_defensive_context": {"verified", "projected"},
            "scoring_environment": {"verified", "projected"},
            "special_teams_context": {"verified", "projected"},
        }
        if explanation.recommendation_type.value == "kicker"
        else {}
    )
    unverified_categories = sorted(
        category
        for category, allowed_statuses in required_statuses.items()
        if not any(
            item.category == category and item.status.value in allowed_statuses
            for item in explanation.evidence
        )
    )
    stale_categories = set()
    for item in explanation.evidence:
        if item.status == "unknown" or item.retrieved_at is None:
            continue
        retrieved_at = item.retrieved_at.astimezone(UTC)
        max_age = FRESHNESS_LIMITS.get(item.category, timedelta(hours=24))
        age = checked_at - retrieved_at
        if age < timedelta(0) or age > max_age:
            stale_categories.add(item.category)

    if not explanation.waiver_candidates_reviewed:
        missing.append("waiver_candidates_reviewed")
    if not explanation.waiver_activity_reviewed:
        missing.append("waiver_activity_reviewed")

    advantages = [
        item.model_dump(mode="json") for item in explanation.evidence if item.impact == "advantage"
    ]
    disadvantages = [
        item.model_dump(mode="json")
        for item in explanation.evidence
        if item.impact == "disadvantage"
    ]
    neutral = [
        item.model_dump(mode="json") for item in explanation.evidence if item.impact == "neutral"
    ]
    statuses = Counter(item.status for item in explanation.evidence)
    complete = not missing and not stale_categories and not unverified_categories

    return {
        "recommendation_type": explanation.recommendation_type,
        "why": explanation.why,
        "advantages": advantages,
        "disadvantages_and_risks": disadvantages,
        "neutral_context_and_unknowns": neutral,
        "explicit_unknowns": [item for item in neutral if item["status"] == "unknown"],
        "no_material_disadvantages_identified": (explanation.no_material_disadvantages_identified),
        "disadvantage_absence_reason": explanation.disadvantage_absence_reason,
        "alternatives": [item.model_dump(mode="json") for item in explanation.alternatives],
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
            "stale_categories": sorted(stale_categories),
            "unverified_categories": unverified_categories,
            "waiver_candidates_reviewed": explanation.waiver_candidates_reviewed,
            "waiver_activity_reviewed": explanation.waiver_activity_reviewed,
        },
        "decision_status": "ready_for_human_review" if complete else "incomplete_evidence",
        "limitations": [
            "This report summarizes supplied evidence; "
            "it does not independently verify source truth.",
            "Verified facts require source provenance and retrieval timestamps.",
            "Live data freshness depends on connected providers and "
            "their latest successful refresh.",
            "Projections and assumptions are not facts; unknowns remain visible.",
        ],
    }
