"""Evidence-first explanation layer for D.N.A. fantasy decisions.

This module does not fetch live NFL, weather, league, or waiver data and does not
invent projections. Callers supply timestamped evidence from authorized sources.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Literal

from .coaching_change import CoachingChangeAssessment, build_coaching_change_report
from .team_storyline import TeamStorylineAssessment, build_team_storyline_report
from .contextual_intelligence import FootballContextAssessment, build_context_report
from .player_team_cascade import CascadeAssessment, build_cascade_report
from .event_intelligence import FootballEvent, build_event_intake_report
from .provider_reliability import (
    ProviderObservation, ProviderProfile, build_provider_reliability_report,
)
from .calibration import (
    ForecastRecord, OutcomeObservation, build_calibration_report,
)
from .opponent_counter import (
    DefensiveAdjustment, OffensiveCounter, build_opponent_counter_report,
)
from .defensive_vulnerability import (
    VulnerabilityObservation, ExploitationEvidence, MatchupCompatibility,
    build_defensive_vulnerability_report,
)
from .strategic_roster_decision import (
    StrategicRosterOpportunity,
    assess_strategic_roster_opportunity as assess_decision_roster_opportunity,
)
from .strategic_roster_management import (
    StrategicRosterOpportunity as ManagementStrategicRosterOpportunity,
    assess_strategic_roster_opportunity as assess_management_roster_opportunity,
)
from .opponent_transaction_intelligence import (
    LeagueTransaction, PlayerAvailability, build_opponent_transaction_report,
)

EvidenceStatus = Literal["verified", "projected", "assumption", "unknown"]
Impact = Literal["advantage", "disadvantage", "neutral"]


@dataclass(frozen=True)
class Evidence:
    category: str
    finding: str
    impact: Impact
    status: EvidenceStatus
    source: str | None = None
    observed_at: str | None = None
    confidence: float | None = None
    relevance: str | None = None

    def validate(self) -> None:
        if not self.category.strip() or not self.finding.strip():
            raise ValueError("Evidence category and finding are required.")
        if self.status not in ("verified", "projected", "assumption", "unknown"):
            raise ValueError("Unsupported evidence status.")
        if self.impact not in ("advantage", "disadvantage", "neutral"):
            raise ValueError("Unsupported evidence impact.")
        if self.status == "verified" and not self.source:
            raise ValueError("Verified evidence must identify its source.")
        if self.confidence is not None and not 0 <= self.confidence <= 1:
            raise ValueError("Confidence must be between 0 and 1.")
        if self.observed_at:
            parsed = datetime.fromisoformat(self.observed_at.replace("Z", "+00:00"))
            if parsed.tzinfo is None:
                raise ValueError("observed_at must include a timezone.")


@dataclass(frozen=True)
class Alternative:
    label: str
    summary: str
    evidence: tuple[Evidence, ...] = ()


@dataclass(frozen=True)
class Recommendation:
    player: str
    action: str
    rationale: str
    evidence: tuple[Evidence, ...]
    alternatives: tuple[Alternative, ...] = ()
    league_position: str | None = None
    weather_relevant: bool = True
    waiver_candidates_reviewed: bool = False
    waiver_activity_reviewed: bool = False
    coaching_change: CoachingChangeAssessment | None = None
    team_storyline_assessments: tuple[TeamStorylineAssessment, ...] = ()
    context_assessments: tuple[FootballContextAssessment, ...] = ()
    cascade_assessments: tuple[CascadeAssessment, ...] = ()
    football_events: tuple[FootballEvent, ...] = ()
    event_intake_as_of: str | None = None
    provider_profiles: tuple[ProviderProfile, ...] = ()
    provider_observations: tuple[ProviderObservation, ...] = ()
    provider_as_of: str | None = None
    prediction_forecasts: tuple[ForecastRecord, ...] = ()
    prediction_outcomes: tuple[OutcomeObservation, ...] = ()
    calibration_as_of: str | None = None
    opportunity_assessment: dict | None = None
    injury_domino_assessment: dict | None = None
    defensive_adjustments: tuple[DefensiveAdjustment, ...] = ()
    offensive_counters: tuple[OffensiveCounter, ...] = ()
    opponent_counter_as_of: str | None = None
    defensive_vulnerability_observations: tuple[VulnerabilityObservation, ...] = ()
    defensive_exploitation_evidence: tuple[ExploitationEvidence, ...] = ()
    defensive_matchup_compatibilities: tuple[MatchupCompatibility, ...] = ()
    defensive_vulnerability_as_of: str | None = None
    opponent_transactions: tuple[LeagueTransaction, ...] = ()
    opponent_player_availability: tuple[PlayerAvailability, ...] = ()
    opponent_transaction_league_id: str | None = None
    opponent_transaction_user_team_id: str | None = None
    opponent_transactions_as_of: str | None = None
    opponent_transaction_history_complete: bool = False
    strategic_roster_opportunities: tuple[
        StrategicRosterOpportunity | ManagementStrategicRosterOpportunity, ...
    ] = ()
    current_matchup_plan: dict | None = None
    upcoming_matchup_plans: tuple[dict, ...] = ()


REQUIRED_CATEGORIES = (
    "player_usage",
    "opponent_defense",
    "offense_availability",
    "defense_availability",
    "league_context",
    "waiver_wire",
)
WEATHER_CATEGORY = "weather"


def build_decision_report(recommendation: Recommendation) -> dict:
    """Build a transparent report; missing required inputs prevent readiness."""
    if not recommendation.player.strip() or not recommendation.action.strip():
        raise ValueError("Player and action are required.")

    for item in recommendation.evidence:
        item.validate()
    for alternative in recommendation.alternatives:
        for item in alternative.evidence:
            item.validate()

    by_category: dict[str, list[Evidence]] = {}
    for item in recommendation.evidence:
        by_category.setdefault(item.category, []).append(item)

    required = list(REQUIRED_CATEGORIES)
    if recommendation.weather_relevant:
        required.append(WEATHER_CATEGORY)

    missing = [category for category in required if category not in by_category]
    if not recommendation.waiver_candidates_reviewed:
        missing.append("waiver_candidates_reviewed")
    if not recommendation.waiver_activity_reviewed:
        missing.append("waiver_activity_reviewed")

    coaching_report = None
    if recommendation.coaching_change is not None:
        coaching_report = build_coaching_change_report(recommendation.coaching_change)
        if coaching_report["assessment_status"] != "ready_for_human_review":
            missing.extend(
                f"coaching_change:{category}"
                for category in coaching_report["coverage"]["missing_categories"]
            )

    team_storyline_reports = [
        build_team_storyline_report(item)
        for item in recommendation.team_storyline_assessments
    ]
    for storyline_report in team_storyline_reports:
        if storyline_report["assessment_status"] != "ready_for_human_review":
            missing.extend(
                f"team_storyline:{storyline_report['team_id']}:{category}"
                for category in storyline_report["coverage"]["missing_categories"]
            )

    context_reports = [build_context_report(item) for item in recommendation.context_assessments]
    for context_report in context_reports:
        if context_report["assessment_status"] != "ready_for_human_review":
            missing.extend(
                f"{context_report['kind']}:{category}"
                for category in context_report["coverage"]["missing_categories"]
            )

    cascade_reports = [build_cascade_report(item) for item in recommendation.cascade_assessments]
    for cascade_report in cascade_reports:
        if cascade_report["assessment_status"] != "ready_for_human_review":
            missing.append("player_team_cascade:impact_links")

    event_report = None
    if recommendation.football_events:
        if not recommendation.event_intake_as_of:
            raise ValueError("event_intake_as_of is required when football events are supplied.")
        event_report = build_event_intake_report(
            recommendation.football_events, as_of=recommendation.event_intake_as_of
        )
        if event_report["intake_status"] != "ready_for_downstream_review":
            missing.append(f"football_event_intake:{event_report['intake_status']}")

    provider_report = None
    if recommendation.provider_profiles or recommendation.provider_observations:
        if not recommendation.provider_as_of:
            raise ValueError("provider_as_of is required when provider data is supplied.")
        provider_report = build_provider_reliability_report(
            recommendation.provider_profiles,
            recommendation.provider_observations,
            as_of=recommendation.provider_as_of,
        )
        if provider_report["report_status"] != "ready_for_downstream_review":
            missing.append(f"provider_reliability:{provider_report['report_status']}")

    opportunity_report = recommendation.opportunity_assessment
    if opportunity_report is not None:
        if not opportunity_report.get("as_of"):
            raise ValueError("Opportunity assessment must include its as_of timestamp.")
        parsed_opportunity_as_of = datetime.fromisoformat(
            opportunity_report["as_of"].replace("Z", "+00:00")
        )
        if parsed_opportunity_as_of.tzinfo is None:
            raise ValueError("Opportunity assessment as_of must include a timezone.")
        if opportunity_report.get("assessment_status") != "ready_for_human_review":
            missing.append("player_opportunity:incomplete_evidence")

    injury_domino_report = recommendation.injury_domino_assessment
    if injury_domino_report is not None:
        if not injury_domino_report.get("as_of"):
            raise ValueError("Injury domino assessment must include its as_of timestamp.")
        parsed_injury_as_of = datetime.fromisoformat(
            injury_domino_report["as_of"].replace("Z", "+00:00")
        )
        if parsed_injury_as_of.tzinfo is None:
            raise ValueError("Injury domino assessment as_of must include a timezone.")
        if injury_domino_report.get("assessment_status") != "ready_for_human_review":
            missing.append("injury_domino:incomplete_evidence")

    opponent_counter_report = None
    if recommendation.defensive_adjustments or recommendation.offensive_counters:
        if not recommendation.opponent_counter_as_of:
            raise ValueError("opponent_counter_as_of is required when opponent adjustment evidence is supplied.")
        opponent_counter_report = build_opponent_counter_report(
            recommendation.defensive_adjustments,
            recommendation.offensive_counters,
            as_of=recommendation.opponent_counter_as_of,
        )
        if opponent_counter_report["assessment_status"] != "ready_for_human_review":
            missing.append("opponent_counter_adjustments:incomplete_evidence")

    defensive_vulnerability_report = None
    if (recommendation.defensive_vulnerability_observations
            or recommendation.defensive_exploitation_evidence
            or recommendation.defensive_matchup_compatibilities):
        if not recommendation.defensive_vulnerability_as_of:
            raise ValueError("defensive_vulnerability_as_of is required when defensive vulnerability evidence is supplied.")
        defensive_vulnerability_report = build_defensive_vulnerability_report(
            recommendation.defensive_vulnerability_observations,
            recommendation.defensive_exploitation_evidence,
            recommendation.defensive_matchup_compatibilities,
            as_of=recommendation.defensive_vulnerability_as_of,
        )
        if defensive_vulnerability_report["assessment_status"] != "ready_for_human_review":
            missing.append("defensive_vulnerability:incomplete_evidence")

    opponent_transaction_report = None
    if recommendation.opponent_transactions or recommendation.opponent_player_availability:
        if not recommendation.opponent_transaction_league_id or not recommendation.opponent_transaction_user_team_id or not recommendation.opponent_transactions_as_of:
            raise ValueError("Opponent transaction league, user team and as_of are required when transaction evidence is supplied.")
        opponent_transaction_report = build_opponent_transaction_report(
            recommendation.opponent_transactions, recommendation.opponent_player_availability,
            league_id=recommendation.opponent_transaction_league_id,
            user_team_id=recommendation.opponent_transaction_user_team_id,
            as_of=recommendation.opponent_transactions_as_of,
            history_complete=recommendation.opponent_transaction_history_complete,
        )
        if opponent_transaction_report["assessment_status"] != "ready_for_human_review":
            missing.append("opponent_transactions:incomplete_evidence")

    strategic_roster_reports = []
    for item in recommendation.strategic_roster_opportunities:
        if isinstance(item, ManagementStrategicRosterOpportunity):
            report = assess_management_roster_opportunity(item)
            if report["decision"] == "monitor":
                missing.append("strategic_roster_management:incomplete_evidence")
        else:
            report = assess_decision_roster_opportunity(item)
            if report["assessment_status"] == "monitor_or_verify":
                missing.append("strategic_roster_management:incomplete_evidence")
        strategic_roster_reports.append(report)

    strategic_leagues = {item.league_id for item in recommendation.strategic_roster_opportunities}
    if len(strategic_leagues) > 1:
        raise ValueError("Strategic roster opportunities from different leagues cannot share one decision report.")
    if any(item.user_team_id == "" for item in recommendation.strategic_roster_opportunities):
        raise ValueError("Strategic roster opportunities require a user team identity.")
    matchup_planning = {
        "current": recommendation.current_matchup_plan,
        "upcoming": list(recommendation.upcoming_matchup_plans),
        "planning_horizon_required": True,
        "review_order": ["current_matchup", "next_matchup", "remaining_schedule", "playoff_horizon"],
    }
    for plan in ([recommendation.current_matchup_plan] if recommendation.current_matchup_plan else []) + list(recommendation.upcoming_matchup_plans):
        if not isinstance(plan, dict) or not plan.get("matchup_id") or not plan.get("as_of") or not plan.get("rationale"):
            raise ValueError("Each matchup plan requires matchup_id, timezone-aware as_of, and rationale.")
        parsed_plan_as_of = datetime.fromisoformat(plan["as_of"].replace("Z", "+00:00"))
        if parsed_plan_as_of.tzinfo is None:
            raise ValueError("Matchup plan as_of must include a timezone.")
        if not plan.get("evidence"):
            missing.append(f"matchup_plan:{plan['matchup_id']}:evidence")

    calibration_report = None
    if recommendation.prediction_forecasts or recommendation.prediction_outcomes:
        if not recommendation.calibration_as_of:
            raise ValueError("calibration_as_of is required when prediction records are supplied.")
        calibration_report = build_calibration_report(
            recommendation.prediction_forecasts,
            recommendation.prediction_outcomes,
            as_of=recommendation.calibration_as_of,
        )

    advantages = [asdict(x) for x in recommendation.evidence if x.impact == "advantage"]
    disadvantages = [asdict(x) for x in recommendation.evidence if x.impact == "disadvantage"]
    neutral = [asdict(x) for x in recommendation.evidence if x.impact == "neutral"]
    unknowns = [asdict(x) for x in recommendation.evidence if x.status == "unknown"]

    counts = {
        status: sum(x.status == status for x in recommendation.evidence)
        for status in ("verified", "projected", "assumption", "unknown")
    }

    return {
        "player": recommendation.player,
        "action": recommendation.action,
        "why": recommendation.rationale,
        "league_position": recommendation.league_position,
        "advantages": advantages,
        "disadvantages_and_risks": disadvantages,
        "neutral_context": neutral,
        "explicit_unknowns": unknowns,
        "alternatives": [
            {
                "label": alt.label,
                "summary": alt.summary,
                "evidence": [asdict(x) for x in alt.evidence],
            }
            for alt in recommendation.alternatives
        ],
        "evidence_summary": counts,
        "coaching_change_assessment": coaching_report,
        "team_storyline_assessments": team_storyline_reports,
        "football_context_assessments": context_reports,
        "player_team_cascade_assessments": cascade_reports,
        "football_event_intake": event_report,
        "provider_reliability": provider_report,
        "prediction_calibration": calibration_report,
        "player_opportunity_assessment": opportunity_report,
        "injury_domino_assessment": injury_domino_report,
        "opponent_counter_adjustment_assessment": opponent_counter_report,
        "defensive_vulnerability_assessment": defensive_vulnerability_report,
        "opponent_transaction_intelligence": opponent_transaction_report,
        "strategic_roster_management": strategic_roster_reports,
        "matchup_planning_horizon": matchup_planning,
        "coverage": {
            "required_categories": required,
            "covered_categories": sorted(by_category),
            "missing_categories": missing,
            "waiver_candidates_reviewed": recommendation.waiver_candidates_reviewed,
            "waiver_activity_reviewed": recommendation.waiver_activity_reviewed,
        },
        "decision_status": "ready_for_human_review" if not missing else "incomplete_evidence",
        "limitations": [
            "This report summarizes supplied evidence; it does not independently verify source truth.",
            "Live data access and refresh must be provided by configured data integrations.",
            "Provider reliability reports validate supplied observations; they do not authenticate or fetch provider feeds.",
            "Prediction calibration scores only immutable forecasts against sourced outcomes; persistence and outcome ingestion are external responsibilities.",
            "Projections and assumptions are not facts; check status and timestamps before acting.",
        ],
    }
