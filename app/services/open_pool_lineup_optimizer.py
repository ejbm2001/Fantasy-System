"""Open-pool-first lineup optimization.

The engine ranks the complete provider-verified free-agent pool before comparing
its best candidates against every eligible player already on the user's roster.
All projections and role-scenario probabilities are explicit upstream inputs.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from math import isfinite
from typing import Any

EXCLUDED_GAME_STATES = {"out", "inactive", "bye", "played", "ir"}
RANKABLE_GAME_STATES = {"active", "probable", "questionable"}
REQUIRED_EVIDENCE = {"projection", "availability", "role", "injury", "game_status"}
EVIDENCE_MAX_AGE = {
    "projection": timedelta(hours=6),
    "availability": timedelta(hours=1),
    "role": timedelta(hours=12),
    "injury": timedelta(hours=2),
    "game_status": timedelta(hours=1),
}
POSITION_ORDER = ("QB", "RB", "WR", "TE", "K", "DEF")
POSITION_ALIASES = {"W/R/T": {"RB", "WR", "TE"}, "FLEX": {"RB", "WR", "TE"}}


def _utc(value: datetime, field_name: str) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{field_name} must be timezone-aware")
    return value.astimezone(UTC)


def _expand_positions(values: tuple[str, ...] | list[str]) -> set[str]:
    expanded: set[str] = set()
    for raw in values:
        value = raw.strip().upper()
        expanded.update(POSITION_ALIASES.get(value, {value}))
    return expanded


@dataclass(frozen=True)
class EvidenceRecord:
    category: str
    source: str
    source_record_id: str
    retrieved_at: datetime
    state: str = "verified"


@dataclass(frozen=True)
class RoleScenario:
    name: str
    probability: float
    projected_points: float
    condition: str
    source: str
    source_record_id: str
    retrieved_at: datetime


@dataclass(frozen=True)
class PlayerOption:
    player_id: str
    name: str
    position: str
    eligible_positions: tuple[str, ...]
    availability: str
    game_status: str
    projected_points: float
    retrieved_at: datetime
    kickoff_at: datetime
    source: str
    source_record_id: str
    evidence: tuple[EvidenceRecord, ...]
    role_scenarios: tuple[RoleScenario, ...] = ()
    droppable: bool = True
    roster_priority_cost: float = 0.0


@dataclass(frozen=True)
class LineupSlot:
    slot_id: str
    eligible_positions: tuple[str, ...]
    starter_player_id: str


@dataclass(frozen=True)
class OpenPoolLineupRequest:
    owner_id: str
    provider: str
    league_id: str
    season: int
    week: int
    checked_at: datetime
    league_configuration_hash: str
    roster_snapshot_complete: bool
    roster_snapshot_id: str
    roster_source: str
    roster_retrieved_at: datetime
    free_agent_pool_complete: bool
    free_agent_pool_snapshot_id: str
    free_agent_pool_source: str
    free_agent_pool_retrieved_at: datetime
    league_settings_verified: bool
    league_settings_source: str
    league_settings_record_id: str
    league_settings_retrieved_at: datetime
    lineup_slots_complete: bool
    roster: tuple[PlayerOption, ...]
    available_players: tuple[PlayerOption, ...]
    lineup_slots: tuple[LineupSlot, ...]
    top_n_per_position: int = 2
    minimum_start_upgrade: float = 0.5


def _validate_snapshot(
    *,
    label: str,
    source: str,
    record_id: str,
    retrieved_at: datetime,
    now: datetime,
    max_age: timedelta,
) -> list[str]:
    issues = []
    if not source.strip() or not record_id.strip():
        issues.append(f"{label}: source provenance is missing")
    try:
        retrieved = _utc(retrieved_at, f"{label} retrieved_at")
    except ValueError as exc:
        return [str(exc)]
    age = now - retrieved
    if age < timedelta(0) or age > max_age:
        issues.append(f"{label}: snapshot is stale or future-dated")
    return issues


def _validate_player(player: PlayerOption, now: datetime) -> list[str]:
    issues: list[str] = []
    if not all(value.strip() for value in (
        player.player_id, player.name, player.position, player.source, player.source_record_id
    )):
        issues.append("player identity and source provenance are required")
    if player.availability not in {"rostered", "available"}:
        issues.append(f"{player.player_id}: availability is not verified")
    if not player.eligible_positions:
        issues.append(f"{player.player_id}: league eligibility is missing")
    if not isfinite(player.projected_points) or player.projected_points < 0:
        issues.append(f"{player.player_id}: projection is invalid")
    if not isfinite(player.roster_priority_cost) or player.roster_priority_cost < 0:
        issues.append(f"{player.player_id}: roster priority cost is invalid")
    try:
        retrieved = _utc(player.retrieved_at, "player retrieved_at")
    except ValueError as exc:
        issues.append(f"{player.player_id}: {exc}")
        retrieved = now
    age = now - retrieved
    if age < timedelta(0) or age > timedelta(hours=6):
        issues.append(f"{player.player_id}: player snapshot is stale or future-dated")
    try:
        _utc(player.kickoff_at, "player kickoff_at")
    except ValueError as exc:
        issues.append(f"{player.player_id}: {exc}")

    records = {record.category.strip().lower(): record for record in player.evidence}
    if len(records) != len(player.evidence):
        issues.append(f"{player.player_id}: duplicate evidence categories are not allowed")
    missing = REQUIRED_EVIDENCE - set(records)
    issues.extend(f"{player.player_id}: missing {category} evidence" for category in sorted(missing))
    for category, record in records.items():
        if not record.source.strip() or not record.source_record_id.strip():
            issues.append(f"{player.player_id}: {category} evidence provenance is missing")
        if record.state != "verified":
            issues.append(f"{player.player_id}: {category} evidence is not verified")
        try:
            evidence_time = _utc(record.retrieved_at, f"{category} evidence timestamp")
        except ValueError as exc:
            issues.append(f"{player.player_id}: {exc}")
            continue
        max_age = EVIDENCE_MAX_AGE.get(category, timedelta(hours=6))
        evidence_age = now - evidence_time
        if evidence_age < timedelta(0) or evidence_age > max_age:
            issues.append(f"{player.player_id}: {category} evidence is stale or future-dated")

    if player.role_scenarios:
        total_probability = 0.0
        for scenario in player.role_scenarios:
            if not all(value.strip() for value in (
                scenario.name, scenario.condition, scenario.source, scenario.source_record_id
            )):
                issues.append(f"{player.player_id}: role scenario provenance is incomplete")
            if not isfinite(scenario.probability) or not 0 < scenario.probability <= 1:
                issues.append(f"{player.player_id}: role scenario probability is invalid")
            if not isfinite(scenario.projected_points) or scenario.projected_points < 0:
                issues.append(f"{player.player_id}: role scenario projection is invalid")
            try:
                scenario_time = _utc(scenario.retrieved_at, "role scenario timestamp")
            except ValueError as exc:
                issues.append(f"{player.player_id}: {exc}")
                continue
            scenario_age = now - scenario_time
            if scenario_age < timedelta(0) or scenario_age > timedelta(hours=6):
                issues.append(f"{player.player_id}: role scenario is stale or future-dated")
            total_probability += scenario.probability
        if abs(total_probability - 1.0) > 1e-6:
            issues.append(f"{player.player_id}: role scenario probabilities must sum to 1")
    return issues


def _expected_points(player: PlayerOption) -> float:
    if not player.role_scenarios:
        return float(player.projected_points)
    return sum(
        scenario.probability * scenario.projected_points
        for scenario in player.role_scenarios
    )


def _candidate_status(player: PlayerOption) -> str:
    return player.game_status.strip().lower()


def _is_locked(player: PlayerOption, now: datetime) -> bool:
    return _candidate_status(player) == "played" or _utc(
        player.kickoff_at, "player kickoff_at"
    ) <= now


def _slot_eligible(player: PlayerOption, slot: LineupSlot) -> bool:
    player_positions = _expand_positions(player.eligible_positions)
    slot_positions = _expand_positions(slot.eligible_positions)
    return player.position.strip().upper() in slot_positions and bool(player_positions & slot_positions)


def optimize_open_pool_lineup(
    request: OpenPoolLineupRequest | dict[str, Any],
) -> dict[str, Any]:
    """Rank the available pool first, then compare its best options to the full roster.

    A recommendation is review-only. The function never submits a lineup change,
    waiver claim, add, or drop.
    """
    item = request if isinstance(request, OpenPoolLineupRequest) else OpenPoolLineupRequest(**request)
    now = _utc(item.checked_at, "checked_at")
    if not item.owner_id.strip() or not item.provider.strip() or not item.league_id.strip():
        raise ValueError("authenticated owner, provider, and exact league identity are required")
    if not 2000 <= item.season <= 2100 or not 1 <= item.week <= 22:
        raise ValueError("season or week is outside the supported range")
    if not 1 <= item.top_n_per_position <= 10:
        raise ValueError("top_n_per_position must be between 1 and 10")
    if item.minimum_start_upgrade < 0 or not isfinite(item.minimum_start_upgrade):
        raise ValueError("minimum_start_upgrade must be finite and non-negative")
    if (
        len(item.league_configuration_hash) != 64
        or any(character not in "0123456789abcdefABCDEF" for character in item.league_configuration_hash)
    ):
        raise ValueError("verified league configuration hash must be a 64-character SHA-256 value")

    blockers = []
    if not item.roster_snapshot_complete:
        blockers.append("complete provider-verified roster snapshot is required")
    if not item.free_agent_pool_complete:
        blockers.append("complete provider-verified free-agent pool is required")
    if not item.league_settings_verified:
        blockers.append("verified league settings and lineup eligibility are required")
    if not item.lineup_slots_complete:
        blockers.append("complete provider-verified starting lineup assignments are required")
    if not item.roster or not item.available_players or not item.lineup_slots:
        blockers.append("roster, available pool, and lineup slots must all be supplied")
    if blockers:
        return {
            "status": "blocked",
            "recommendations": [],
            "best_two_available_by_position": {},
            "blockers": blockers,
            "execution": "not_performed",
        }

    snapshot_issues = []
    snapshot_issues.extend(_validate_snapshot(
        label="roster", source=item.roster_source, record_id=item.roster_snapshot_id,
        retrieved_at=item.roster_retrieved_at, now=now, max_age=timedelta(minutes=15),
    ))
    snapshot_issues.extend(_validate_snapshot(
        label="free-agent pool", source=item.free_agent_pool_source,
        record_id=item.free_agent_pool_snapshot_id,
        retrieved_at=item.free_agent_pool_retrieved_at, now=now, max_age=timedelta(minutes=30),
    ))
    snapshot_issues.extend(_validate_snapshot(
        label="league settings", source=item.league_settings_source,
        record_id=item.league_settings_record_id,
        retrieved_at=item.league_settings_retrieved_at, now=now, max_age=timedelta(hours=24),
    ))
    if snapshot_issues:
        return {
            "status": "blocked",
            "recommendations": [],
            "best_two_available_by_position": {},
            "blockers": snapshot_issues,
            "execution": "not_performed",
        }

    roster_ids = [player.player_id for player in item.roster]
    available_ids = [player.player_id for player in item.available_players]
    if len(roster_ids) != len(set(roster_ids)) or len(available_ids) != len(set(available_ids)):
        raise ValueError("player IDs must be unique within each provider snapshot")
    if set(roster_ids) & set(available_ids):
        raise ValueError("a player cannot be both rostered and available in the same snapshot")
    if any(player.availability != "rostered" for player in item.roster):
        raise ValueError("every current-roster player must have rostered availability")
    if any(player.availability != "available" for player in item.available_players):
        raise ValueError("every pool member must be provider-confirmed available")
    if len({slot.slot_id for slot in item.lineup_slots}) != len(item.lineup_slots):
        raise ValueError("lineup slot IDs must be unique")
    starter_ids = [slot.starter_player_id for slot in item.lineup_slots]
    if len(starter_ids) != len(set(starter_ids)):
        raise ValueError("a rostered player cannot occupy multiple starting slots")

    player_issues = []
    for player in (*item.roster, *item.available_players):
        player_issues.extend(_validate_player(player, now))
    if player_issues:
        return {
            "status": "blocked",
            "recommendations": [],
            "best_two_available_by_position": {},
            "blockers": player_issues,
            "execution": "not_performed",
        }

    roster_by_id = {player.player_id: player for player in item.roster}
    for slot in item.lineup_slots:
        if slot.starter_player_id not in roster_by_id:
            raise ValueError(f"starter {slot.starter_player_id} is not in the verified roster")
        if not _slot_eligible(roster_by_id[slot.starter_player_id], slot):
            raise ValueError(f"starter {slot.starter_player_id} is not eligible for {slot.slot_id}")

    excluded = []
    rankable = []
    unknown = []
    for player in item.available_players:
        state = _candidate_status(player)
        if state in EXCLUDED_GAME_STATES:
            excluded.append({"player_id": player.player_id, "reason": state})
        elif _is_locked(player, now):
            excluded.append({"player_id": player.player_id, "reason": "already_started_or_locked"})
        elif state in RANKABLE_GAME_STATES:
            rankable.append(player)
        else:
            unknown.append(player.player_id)

    if unknown:
        return {
            "status": "partial",
            "recommendations": [],
            "best_two_available_by_position": {},
            "excluded_candidates": excluded,
            "blockers": [
                f"{player_id}: game status is unknown; full-pool ranking withheld"
                for player_id in unknown
            ],
            "execution": "not_performed",
        }

    by_position: dict[str, list[PlayerOption]] = {}
    for position in POSITION_ORDER:
        candidates = [p for p in rankable if p.position.strip().upper() == position]
        candidates.sort(key=lambda p: (-_expected_points(p), p.player_id))
        by_position[position] = candidates[: item.top_n_per_position]

    best_two = {
        position: [
            {
                "player_id": player.player_id,
                "name": player.name,
                "position": position,
                "expected_weekly_points": round(_expected_points(player), 3),
                "game_status": _candidate_status(player),
                "kickoff_at": _utc(player.kickoff_at, "player kickoff_at").isoformat(),
                "role_scenarios": [
                    {
                        "name": scenario.name,
                        "condition": scenario.condition,
                        "probability": scenario.probability,
                        "projected_points": scenario.projected_points,
                        "source": scenario.source,
                        "source_record_id": scenario.source_record_id,
                    }
                    for scenario in player.role_scenarios
                ],
            }
            for player in candidates
        ]
        for position, candidates in by_position.items()
        if candidates
    }

    roster_comparisons = []
    starter_comparisons = []
    recommendations = []
    for position, candidates in by_position.items():
        for candidate in candidates:
            shared_roster = []
            for roster_player in item.roster:
                shared_slots = [
                    slot for slot in item.lineup_slots
                    if _slot_eligible(candidate, slot) and _slot_eligible(roster_player, slot)
                ]
                if not shared_slots:
                    continue
                best_shared_slot = min(
                    shared_slots,
                    key=lambda slot: (slot.slot_id != "FLEX", slot.slot_id),
                )
                delta = _expected_points(candidate) - _expected_points(roster_player)
                comparison = {
                    "available_player_id": candidate.player_id,
                    "available_player_name": candidate.name,
                    "position": position,
                    "current_player_id": roster_player.player_id,
                    "current_player_name": roster_player.name,
                    "current_roster_role": (
                        "starter" if roster_player.player_id in starter_ids else "bench"
                    ),
                    "shared_lineup_slot": best_shared_slot.slot_id,
                    "available_expected_points": round(_expected_points(candidate), 3),
                    "current_expected_points": round(_expected_points(roster_player), 3),
                    "expected_point_advantage": round(delta, 3),
                    "candidate_outscores_current_player": delta > 0,
                    "current_slot_locked": _is_locked(roster_player, now),
                    "candidate_kickoff_at": _utc(candidate.kickoff_at, "candidate kickoff_at").isoformat(),
                    "current_player_kickoff_at": _utc(roster_player.kickoff_at, "roster player kickoff_at").isoformat(),
                    "late_swap_eligible": (
                        not _is_locked(roster_player, now)
                        and _utc(candidate.kickoff_at, "candidate kickoff_at")
                        > _utc(roster_player.kickoff_at, "roster player kickoff_at")
                    ),
                }
                shared_roster.append((roster_player, comparison))
                roster_comparisons.append(comparison)

            eligible_starters = [
                (slot, roster_by_id[slot.starter_player_id])
                for slot in item.lineup_slots
                if _slot_eligible(candidate, slot)
                and not _is_locked(roster_by_id[slot.starter_player_id], now)
            ]
            if not eligible_starters:
                starter_comparisons.append({
                    "available_player_id": candidate.player_id,
                    "available_player_name": candidate.name,
                    "position": position,
                    "comparison_status": "all_eligible_starters_locked",
                })
                continue
            slot, weakest_starter = min(
                eligible_starters,
                key=lambda pair: (_expected_points(pair[1]), pair[0].slot_id),
            )
            delta = _expected_points(candidate) - _expected_points(weakest_starter)
            comparison = {
                "available_player_id": candidate.player_id,
                "available_player_name": candidate.name,
                "position": position,
                "compared_against_player_id": weakest_starter.player_id,
                "compared_against_player_name": weakest_starter.name,
                "lineup_slot": slot.slot_id,
                "available_expected_points": round(_expected_points(candidate), 3),
                "current_starter_expected_points": round(_expected_points(weakest_starter), 3),
                "expected_point_advantage": round(delta, 3),
                "candidate_kickoff_at": _utc(candidate.kickoff_at, "candidate kickoff_at").isoformat(),
                "current_starter_kickoff_at": _utc(weakest_starter.kickoff_at, "starter kickoff_at").isoformat(),
                "late_swap_eligible": (
                    _utc(candidate.kickoff_at, "candidate kickoff_at")
                    > _utc(weakest_starter.kickoff_at, "starter kickoff_at")
                ),
                "comparison_status": (
                    "potential_lineup_upgrade"
                    if delta > item.minimum_start_upgrade
                    else "no_lineup_upgrade"
                ),
            }
            starter_comparisons.append(comparison)
            if delta > item.minimum_start_upgrade:
                bench = [
                    player for player in item.roster
                    if player.player_id not in starter_ids and player.droppable
                ]
                drop = min(
                    bench,
                    key=lambda player: (
                        _expected_points(player) + player.roster_priority_cost,
                        player.player_id,
                    ),
                    default=None,
                )
                recommendations.append({
                    **comparison,
                    "suggested_action": "consider_add_and_start",
                    "drop_candidate": (
                        {
                            "player_id": drop.player_id,
                            "name": drop.name,
                            "expected_weekly_points": round(_expected_points(drop), 3),
                            "roster_priority_cost": drop.roster_priority_cost,
                        }
                        if drop else None
                    ),
                    "requires_human_review": True,
                })

    recommendations.sort(
        key=lambda row: (-row["expected_point_advantage"], row["available_player_id"])
    )
    return {
        "status": "evaluated",
        "owner_id": item.owner_id,
        "provider": item.provider.lower(),
        "league_id": item.league_id,
        "season": item.season,
        "week": item.week,
        "checked_at": now.isoformat(),
        "ranking_method": "provider_available_pool_expected_weekly_points",
        "best_two_available_by_position": best_two,
        "comparisons_to_current_roster": roster_comparisons,
        "comparisons_to_current_starters": starter_comparisons,
        "recommendations": recommendations,
        "excluded_candidates": excluded,
        "ranking_completeness": "complete",
        "decision_authority": "human_review_required",
        "execution": "not_performed",
        "limitations": [
            "The provider must supply a complete, fresh roster and available-player pool.",
            "All projections and role-scenario probabilities are upstream inputs.",
            "Conditional teammate-return scenarios are displayed and weighted only when supplied.",
            "A candidate is compared with every rostered player eligible for the same lineup slot.",
            "Kickoff times identify locked players and whether a later-starting candidate preserves a late-swap window.",
            "No transaction or lineup change is executed by this optimizer.",
        ],
    }
