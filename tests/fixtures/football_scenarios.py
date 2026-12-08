"""Reusable, explicitly synthetic football scenarios for offline D.N.A. acceptance tests.

Nothing in this module is live NFL data, a player forecast, or an accuracy observation.
"""

from datetime import UTC, datetime

SYNTHETIC_NOW = datetime(2026, 12, 7, 15, 0, tzinfo=UTC)

SYNTHETIC_LEAGUES = {
    "return_of_masters": {
        "provider_league_id": "synthetic-return",
        "scoring": {"format": "ppr", "pass_td": 6, "rush_td": 6},
        "roster": {"QB": 1, "RB": 2, "WR": 2, "TE": 1, "W/R/T": 1, "K": 1, "DEF": 1},
        "bench": 6,
        "ir": 2,
        "playoffs": {"weeks": [15, 16, 17], "bye_weeks": [15]},
    },
    "house_of_pain": {
        "provider_league_id": "synthetic-house",
        "scoring": {"format": "half_ppr", "pass_td": 4, "rush_td": 6},
        "roster": {"QB": 1, "RB": 2, "WR": 3, "TE": 1, "W/R/T": 1, "K": 1, "DEF": 1},
        "bench": 5,
        "ir": 1,
        "playoffs": {"weeks": [15, 16, 17], "bye_weeks": []},
    },
}

SYNTHETIC_FOOTBALL_CONTEXT = {
    "backup_after_starter_inactive": {
        "starter_status": "OUT",
        "backup_status": "ACTIVE",
        "backup_practice": "FULL",
        "snap_share_pct": 78,
        "route_participation_pct": 84,
        "targets": 6,
        "carries": 11,
        "red_zone_touches": 2,
        "offensive_line_status": "ONE_STARTER_QUESTIONABLE",
        "opponent_pressure_rate_pct": 36,
        "game_script": "FAVORABLE_CLOSE_GAME",
    },
    "kicker_outdoor_wind": {
        "stadium_type": "OUTDOOR",
        "wind_mph": 21,
        "gust_mph": 31,
        "precipitation": "LIGHT_RAIN",
        "temperature_f": 39,
        "kicker_status": "ACTIVE_FULL_PRACTICE",
        "quarterback_status": "ACTIVE",
        "offensive_line_status": "ONE_STARTER_LIMITED",
        "scoring_weapon_status": "QUESTIONABLE",
    },
    "defense_pressure_matchup": {
        "opponent_qb_status": "QUESTIONABLE",
        "opponent_ol_status": "TWO_STARTERS_OUT",
        "pressure_rate_pct": 39,
        "sacks_allowed_per_game": 3.2,
        "turnover_opportunity": "ABOVE_BASELINE",
        "red_zone_defense": "BELOW_AVERAGE",
        "defensive_front_status": "ACTIVE",
        "secondary_status": "ONE_STARTER_QUESTIONABLE",
    },
    "waiver_candidate": {
        "candidate_snap_share_pct": 72,
        "candidate_route_participation_pct": 68,
        "candidate_targets": 5,
        "candidate_red_zone_touches": 2,
        "acquisition_priority": 2,
        "acquisition_probability": "UNCERTAIN",
        "intent": "TEMPORARY",
        "short_horizon_weeks": 2,
        "long_horizon_weeks": 5,
        "suggested_drop": "LOW_USAGE_BENCH_PLAYER",
    },
}

COMMON_CATEGORIES = {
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

TYPE_CATEGORIES = {
    "start_sit": {"lineup_fit", "game_script"},
    "waiver": {"roster_fit", "add_drop_value", "short_long_term_outlook"},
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


def explanation_payload(recommendation_type: str, *, overrides: dict | None = None) -> dict:
    """Build a complete synthetic explanation payload with explicit provenance."""
    if recommendation_type not in TYPE_CATEGORIES:
        raise ValueError(f"unsupported synthetic recommendation type: {recommendation_type}")

    categories = COMMON_CATEGORIES | TYPE_CATEGORIES[recommendation_type] | {"weather"}
    evidence = []
    for category in sorted(categories):
        item = {
            "category": category,
            "finding": f"Synthetic scenario evidence for {category}.",
            "impact": "advantage",
            "status": "projected",
            "confidence": 0.75,
            "source": f"synthetic-fixture:{category}",
            "retrieved_at": SYNTHETIC_NOW.isoformat(),
        }
        if category == "opponent_defense":
            item["impact"] = "disadvantage"
        if category == "defense_availability":
            item.update({"impact": "neutral", "status": "unknown"})
            item.pop("source")
            item.pop("retrieved_at")
        if category == "league_context":
            item["status"] = "verified"
        if overrides and category in overrides:
            item.update(overrides[category])
            if item["status"] == "unknown":
                item.update({"impact": "neutral"})
                item.pop("source", None)
                item.pop("retrieved_at", None)
        evidence.append(item)

    return {
        "recommendation_type": recommendation_type,
        "why": (
            "The synthetic role, matchup, availability and league context "
            "support review of this option."
        ),
        "evidence": evidence,
        "alternatives": [
            {
                "label": "Synthetic alternative",
                "rationale": "A lower-upside alternative with a different risk profile.",
                "advantages": ["More stable role"],
                "disadvantages": ["Lower projected opportunity"],
            }
        ],
        "weather_relevant": True,
        "waiver_candidates_reviewed": True,
        "waiver_activity_reviewed": True,
    }
}
