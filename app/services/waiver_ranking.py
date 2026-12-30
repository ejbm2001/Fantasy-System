"""Evidence-gated top-N waiver ranking built on the canonical add/drop optimizer.

The ranking layer does not invent projections or probabilities. Each candidate must
carry a complete add/drop decision, pass the authenticated waiver-pool eligibility
check, and include fresh, verified game-state provenance. Rankings are separated by
position and by the decision's temporary/permanent horizon.
"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from math import isfinite
from collections.abc import Mapping, Sequence
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy.orm import Session

from app.services.waiver_availability import WaiverPoolSnapshot
from app.services.waiver_optimizer import WaiverOptimizationInput, optimize_waiver_move

GAME_STATE_MAX_AGE = timedelta(hours=6)


class WaiverRankingCandidate(BaseModel):
    """One candidate and its provider-attributed pregame availability evidence."""

    model_config = ConfigDict(extra="forbid")

    decision: WaiverOptimizationInput
    game_state: Literal["not_started", "in_progress", "final", "unknown"]
    game_state_source: str = Field(min_length=1, max_length=160)
    game_state_record_id: str = Field(min_length=1, max_length=160)
    game_state_retrieved_at: datetime
    game_state_verification: Literal["verified", "inferred", "unknown", "conflicted"]

    @field_validator("game_state_retrieved_at")
    @classmethod
    def require_aware_time(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("game-state retrieval timestamp must include a timezone")
        return value.astimezone(UTC)


def _candidate(value: WaiverRankingCandidate | Mapping[str, Any]) -> WaiverRankingCandidate:
    if isinstance(value, WaiverRankingCandidate):
        return value
    return WaiverRankingCandidate.model_validate(value)


def rank_waiver_candidates(
    session: Session,
    candidates: Sequence[WaiverRankingCandidate | Mapping[str, Any]],
    *,
    pool: WaiverPoolSnapshot,
    top_n: int = 5,
    positions: Sequence[str] = ("QB", "RB", "WR", "TE", "K", "DEF"),
    now: datetime | None = None,
) -> dict[str, Any]:
    """Rank eligible waiver candidates independently by position.

    Each candidate is a pairwise add/drop comparison. A complete, fresh provider
    pool is mandatory; the underlying optimizer enforces tenant/league scope,
    roster membership, candidate availability and category-specific evidence.
    Candidates are excluded if their game has started, game state is unknown,
    game-state evidence is not verified/fresh, or the player is on bye.
    """
    checked_at = now or datetime.now(UTC)
    if checked_at.tzinfo is None or checked_at.utcoffset() is None:
        raise ValueError("ranking clock must include a timezone")
    checked_at = checked_at.astimezone(UTC)
    if isinstance(top_n, bool) or not 1 <= top_n <= 25:
        raise ValueError("top_n must be between 1 and 25")
    normalized_positions = tuple(dict.fromkeys(str(p).strip().upper() for p in positions))
    if not normalized_positions or any(not p for p in normalized_positions):
        raise ValueError("at least one valid position is required")
    if pool is None or not pool.complete:
        raise ValueError("a complete provider-verified waiver pool is required")

    parsed = [_candidate(value) for value in candidates]
    if not parsed:
        raise ValueError("candidate list cannot be empty")

    first = parsed[0].decision
    scope = (
        first.owner_id, first.provider.strip().lower(), first.league_id,
        first.season, first.week, first.league_configuration_hash.lower(),
    )
    seen_ids: set[str] = set()
    ranked: dict[str, list[dict[str, Any]]] = {position: [] for position in normalized_positions}
    excluded: list[dict[str, str]] = []

    pool_age = checked_at - pool.retrieved_at
    if pool_age < timedelta(0) or pool_age > timedelta(minutes=30):
        raise ValueError("provider waiver pool is stale or future-dated")
    if (
        pool.owner_id != first.owner_id
        or pool.provider.strip().lower() != first.provider.strip().lower()
        or pool.provider_league_id != first.league_id
        or pool.season != first.season
        or pool.verification_state != "verified"
        or pool.source_provider.strip().lower() != first.provider.strip().lower()
        or not pool.source_record_id.strip()
    ):
        raise ValueError("waiver pool does not match the exact verified decision scope")

    for candidate in parsed:
        decision = candidate.decision
        candidate_id = decision.add_player.player_id
        position = decision.add_player.position
        if candidate_id in seen_ids:
            raise ValueError(f"duplicate candidate player ID: {candidate_id}")
        seen_ids.add(candidate_id)

        candidate_scope = (
            decision.owner_id, decision.provider.strip().lower(), decision.league_id,
            decision.season, decision.week, decision.league_configuration_hash.lower(),
        )
        if candidate_scope != scope:
            raise ValueError("candidates must share the same exact owner/league/week/scoring scope")
        if position not in normalized_positions:
            excluded.append({"player_id": candidate_id, "reason": "position_not_requested"})
            continue
        if candidate.game_state_verification != "verified":
            excluded.append({"player_id": candidate_id, "reason": "game_state_not_verified"})
            continue
        state_age = checked_at - candidate.game_state_retrieved_at
        if state_age < timedelta(0) or state_age > GAME_STATE_MAX_AGE:
            excluded.append({"player_id": candidate_id, "reason": "game_state_stale_or_future_dated"})
            continue
        if candidate.game_state != "not_started":
            excluded.append({"player_id": candidate_id, "reason": f"game_{candidate.game_state}"})
            continue
        if decision.week in decision.add_player.bye_weeks:
            excluded.append({"player_id": candidate_id, "reason": "bye_week"})
            continue

        try:
            evaluation = optimize_waiver_move(
                session=session, decision=decision, pool=pool, now=checked_at,
            )
        except ValueError as exc:
            excluded.append({"player_id": candidate_id, "reason": str(exc)[:300]})
            continue

        if evaluation.get("status") != "EVALUATED":
            excluded.append({"player_id": candidate_id, "reason": "optimizer_blocked"})
            continue
        value_key = (
            "expected_short_term_delta"
            if decision.move_intent == "temporary"
            else "expected_full_horizon_delta"
        )
        score = float(evaluation[value_key])
        if not isfinite(score):
            excluded.append({"player_id": candidate_id, "reason": "non_finite_value"})
            continue
        ranked[position].append({
            "player_id": candidate_id,
            "position": position,
            "nfl_team": decision.add_player.nfl_team,
            "role_summary": decision.add_player.role_summary,
            "move_intent": decision.move_intent,
            "ranking_basis": value_key,
            "ranking_value_points": round(score, 4),
            "short_term_value_points": evaluation["expected_short_term_delta"],
            "full_horizon_value_points": evaluation["expected_full_horizon_delta"],
            "probability_add_outscores_drop": evaluation[
                "probability_add_outscores_drop_short_term"
                if decision.move_intent == "temporary"
                else "probability_add_outscores_drop_over_horizon"
            ],
            "drop_player_id": decision.drop_player.player_id,
            "evidence_confidence_floor": evaluation["evidence_confidence_floor"],
            "evidence_provenance": evaluation["evidence_provenance"],
            "game_state_provenance": {
                "state": candidate.game_state,
                "verification": candidate.game_state_verification,
                "source": candidate.game_state_source,
                "source_record_id": candidate.game_state_record_id,
                "retrieved_at": candidate.game_state_retrieved_at.isoformat(),
            },
            "scenario_probability_calibrated": False,
            "evaluation": evaluation,
        })

    for position, entries in ranked.items():
        entries.sort(
            key=lambda item: (
                item["ranking_value_points"], item["short_term_value_points"],
                item["evidence_confidence_floor"], item["player_id"],
            ),
            reverse=True,
        )
        ranked[position] = [
            {**entry, "rank": index + 1}
            for index, entry in enumerate(entries[:top_n])
        ]

    return {
        "model_version": "dna-waiver-ranking-1",
        "status": "evaluated",
        "scope": {
            "owner_id": first.owner_id,
            "provider": first.provider.lower(),
            "league_id": first.league_id,
            "season": first.season,
            "week": first.week,
            "league_configuration_hash": first.league_configuration_hash.lower(),
        },
        "pool": {
            "complete": pool.complete,
            "retrieved_at": pool.retrieved_at.isoformat(),
            "source": pool.source_provider,
            "source_record_id": pool.source_record_id,
        },
        "top_n_per_position": top_n,
        "rankings": ranked,
        "excluded_candidates": excluded,
        "uncertainty": {
            "candidate_projections_are_upstream_inputs": True,
            "scenario_probabilities_calibrated": False,
            "ranking_is_not_a_win_probability": True,
        },
        "checked_at": checked_at.isoformat(),
    }
