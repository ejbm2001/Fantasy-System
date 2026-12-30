"""Complete-pool, evidence-gated waiver candidate ranking.

This service ranks only candidates from a complete provider-verified pool. Every
pool member must have an explicit current eligibility record and a scenario-based
add/drop evaluation. A missing candidate never silently disappears from ranking.
"""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from math import isfinite
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import LeagueProfileRow
from app.services.waiver_availability import WaiverPoolSnapshot
from app.services.waiver_optimizer import WaiverOptimizationInput, optimize_waiver_move


ELIGIBILITY_MAX_AGE = timedelta(hours=4)
EXCLUDED_STATUSES = {"out", "inactive", "bye", "played"}
RANKABLE_STATUSES = {"active", "probable", "questionable"}


@dataclass(frozen=True)
class WaiverCandidateEligibility:
    player_id: str
    status: str
    verified: bool
    source: str
    source_record_id: str
    retrieved_at: datetime
    kickoff_at: datetime

    def __post_init__(self) -> None:
        if not all(value.strip() for value in (
            self.player_id, self.status, self.source, self.source_record_id
        )):
            raise ValueError("waiver eligibility identity and provenance are required")
        if self.retrieved_at.tzinfo is None or self.retrieved_at.utcoffset() is None:
            raise ValueError("waiver eligibility retrieved_at must be timezone-aware")
        if self.kickoff_at.tzinfo is None or self.kickoff_at.utcoffset() is None:
            raise ValueError("waiver eligibility kickoff_at must be timezone-aware")


def rank_waiver_candidates(
    session: Session,
    decisions: Sequence[WaiverOptimizationInput | Mapping[str, Any]],
    *,
    authenticated_owner_id: str,
    pool: WaiverPoolSnapshot | None,
    eligibility: Mapping[str, WaiverCandidateEligibility],
    top_n: int = 5,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Return up to top_n add candidates per position from the entire league pool.

    One explicit best-drop comparison is required for each pool member. Ranking uses
    the optimizer's expected point delta: short-term delta for temporary intent and
    full-horizon delta for permanent intent. No invented composite score or odds.
    """
    if not authenticated_owner_id.strip():
        raise PermissionError("authenticated owner identity is required")
    if pool is not None and pool.owner_id != authenticated_owner_id:
        raise PermissionError("waiver pool does not belong to the authenticated owner")
    checked_at = now or datetime.now(UTC)
    if checked_at.tzinfo is None or checked_at.utcoffset() is None:
        raise ValueError("now must include a timezone")
    checked_at = checked_at.astimezone(UTC)
    if top_n < 1 or top_n > 25:
        raise ValueError("top_n must be between 1 and 25")
    if pool is None:
        return {"status": "blocked", "blockers": ["complete provider waiver pool is required"], "rankings": {}}
    if pool.verification_state != "verified" or not pool.complete:
        return {"status": "blocked", "blockers": ["waiver pool is unverified or incomplete"], "rankings": {}}
    if pool.source_provider.strip().lower() != pool.provider.strip().lower() or not pool.source_record_id.strip():
        return {"status": "blocked", "blockers": ["waiver pool source provenance is missing or unauthorized"], "rankings": {}}
    profile = session.scalar(
        select(LeagueProfileRow).where(
            LeagueProfileRow.owner_id == pool.owner_id,
            LeagueProfileRow.provider == pool.provider.strip().lower(),
            LeagueProfileRow.provider_user_id == pool.provider_user_id,
            LeagueProfileRow.provider_league_id == pool.provider_league_id,
            LeagueProfileRow.season == pool.season,
        )
    )
    if profile is None or profile.verification_state != "verified":
        return {"status": "blocked", "blockers": ["provider-verified league profile does not match waiver pool"], "rankings": {}}
    if pool.retrieved_at.tzinfo is None or pool.retrieved_at.utcoffset() is None:
        return {"status": "blocked", "blockers": ["waiver pool timestamp is not timezone-aware"], "rankings": {}}
    pool_age = checked_at - pool.retrieved_at.astimezone(UTC)
    if pool_age < timedelta(0) or pool_age > timedelta(minutes=30):
        return {"status": "blocked", "blockers": ["waiver pool is stale or future-dated"], "rankings": {}}

    pool_ids = tuple(pool.available_player_ids)
    if not pool_ids or len(pool_ids) != len(set(pool_ids)) or any(not value.strip() for value in pool_ids):
        return {"status": "blocked", "blockers": ["waiver pool identities are empty or duplicated"], "rankings": {}}
    decisions_by_add: dict[str, WaiverOptimizationInput] = {}
    for raw in decisions:
        item = raw if isinstance(raw, WaiverOptimizationInput) else WaiverOptimizationInput.model_validate(raw)
        add_id = item.add_player.player_id
        if add_id in decisions_by_add:
            return {"status": "blocked", "blockers": [f"duplicate add/drop evaluation for {add_id}"], "rankings": {}}
        decisions_by_add[add_id] = item
    missing = sorted(set(pool_ids) - set(decisions_by_add))
    extra = sorted(set(decisions_by_add) - set(pool_ids))
    if missing or extra:
        return {
            "status": "blocked",
            "blockers": [
                *(f"pool candidate missing evaluation: {player_id}" for player_id in missing),
                *(f"evaluation candidate not in complete pool: {player_id}" for player_id in extra),
            ],
            "rankings": {},
        }
    if set(eligibility) != set(pool_ids):
        return {
            "status": "blocked",
            "blockers": ["eligibility evidence must cover every player in the complete pool exactly once"],
            "rankings": {},
        }

    common_scope = None
    for player_id in pool_ids:
        item = decisions_by_add[player_id]
        scope = (
            item.owner_id, item.provider.lower(), item.league_id, item.season, item.week,
            item.league_configuration_hash.lower(),
        )
        if common_scope is None:
            common_scope = scope
        elif scope != common_scope:
            return {"status": "blocked", "blockers": ["candidate evaluations cross league or team scopes"], "rankings": {}}
        if (
            item.owner_id != pool.owner_id
            or item.provider.lower() != pool.provider.lower()
            or item.league_id != pool.provider_league_id
            or item.season != pool.season
        ):
            return {"status": "blocked", "blockers": [f"candidate {player_id} does not match waiver pool scope"], "rankings": {}}
        record = eligibility[player_id]
        if record.player_id != player_id or not record.verified:
            return {"status": "blocked", "blockers": [f"candidate {player_id} has missing or unverified eligibility"], "rankings": {}}
        retrieved = record.retrieved_at.astimezone(UTC)
        age = checked_at - retrieved
        if age < timedelta(0) or age > ELIGIBILITY_MAX_AGE:
            return {"status": "blocked", "blockers": [f"candidate {player_id} eligibility is stale or future-dated"], "rankings": {}}
        status = record.status.strip().lower()
        if status not in EXCLUDED_STATUSES | RANKABLE_STATUSES:
            return {"status": "blocked", "blockers": [f"candidate {player_id} eligibility status is unknown"], "rankings": {}}
        if status in RANKABLE_STATUSES and record.kickoff_at.astimezone(UTC) <= checked_at:
            return {"status": "blocked", "blockers": [f"candidate {player_id} has already reached kickoff but is not marked played"], "rankings": {}}

    by_position: dict[str, dict[str, list[dict[str, Any]]]] = defaultdict(lambda: defaultdict(list))
    excluded: list[dict[str, str]] = []
    blocked: list[dict[str, str]] = []
    for player_id in pool_ids:
        record = eligibility[player_id]
        status = record.status.strip().lower()
        item = decisions_by_add[player_id]
        position = item.add_player.position.upper()
        if status in EXCLUDED_STATUSES:
            excluded.append({"player_id": player_id, "position": position, "reason": status})
            continue
        try:
            result = optimize_waiver_move(session, item, pool=pool, now=checked_at)
        except ValueError as exc:
            blocked.append({"player_id": player_id, "position": position, "reason": str(exc)})
            continue
        if result["status"] != "EVALUATED" or result["recommendation"] != "add":
            excluded.append({
                "player_id": player_id,
                "position": position,
                "reason": "no_positive_scenario_value" if result["status"] == "EVALUATED" else "optimizer_blocked",
            })
            continue
        metric_name = (
            "expected_short_term_delta"
            if item.move_intent == "temporary"
            else "expected_full_horizon_delta"
        )
        metric = float(result[metric_name])
        if not isfinite(metric):
            blocked.append({"player_id": player_id, "position": position, "reason": "non-finite ranking metric"})
            continue
        by_position[position][item.move_intent].append({
            "player_id": player_id,
            "position": position,
            "drop_player_id": item.drop_player.player_id,
            "move_intent": item.move_intent,
            "ranking_basis": metric_name,
            "expected_value_delta": round(metric, 4),
            "short_term_delta": result["expected_short_term_delta"],
            "full_horizon_delta": result["expected_full_horizon_delta"],
            "probability_add_outscores_drop": (
                result["probability_add_outscores_drop_short_term"]
                if item.move_intent == "temporary"
                else result["probability_add_outscores_drop_over_horizon"]
            ),
            "probability_calibrated": False,
            "evidence_confidence_floor": result["evidence_confidence_floor"],
            "evidence_provenance": result["evidence_provenance"],
            "risks": result["risks"],
            "status": "candidate_for_human_review",
        })

    rankings = {}
    for position, intents in sorted(by_position.items()):
        rankings[position] = {}
        for move_intent, candidates in sorted(intents.items()):
            candidates.sort(key=lambda row: (-row["expected_value_delta"], row["player_id"]))
            rankings[position][move_intent] = candidates[:top_n]

    return {
        "status": "partial" if blocked else "evaluated",
        "ranking_completeness": "partial" if blocked else "complete",
        "owner_id": pool.owner_id,
        "provider": pool.provider.lower(),
        "league_id": pool.provider_league_id,
        "season": pool.season,
        "pool_source": pool.source_provider,
        "pool_source_record_id": pool.source_record_id,
        "pool_retrieved_at": pool.retrieved_at.astimezone(UTC).isoformat(),
        "checked_at": checked_at.isoformat(),
        "pool_candidate_count": len(pool_ids),
        "ranked_candidate_count": sum(len(rows) for intents in rankings.values() for rows in intents.values()),
        "top_n_per_position": top_n,
        "ranking_method": "scenario_expected_point_delta_no_composite_score",
        "rankings": rankings,
        "excluded_candidates": excluded,
        "blocked_candidates": blocked,
        "limitations": [
            "The complete provider pool and one explicit add/drop evaluation per pool member are mandatory.",
            "Each candidate is compared against its supplied drop candidate; drop selection quality is upstream.",
            "Projection scenarios and probabilities are supplied upstream and are not calibrated here.",
            "A ranked candidate is a human-review option, not an automatic roster transaction.",
        ],
    }
