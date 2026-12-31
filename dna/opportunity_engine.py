"""Evidence-gated player opportunity and injury-domino analysis.

The engine links explicit injury and depth-chart records, then summarizes
historical usage. It does not invent replacement relationships, projections,
fantasy points or win-probability changes.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime
import math
from typing import Any

USAGE_METRICS = (
    "offensive_snaps", "snap_share", "routes_run", "route_participation",
    "targets", "receptions", "carries", "rush_yards", "receiving_yards",
    "red_zone_touches", "red_zone_targets", "goal_line_carries",
)
INJURY_BLOCKING_STATUSES = {"out", "injured_reserve", "physically_unable_to_perform"}


def _parse_time(value: str, field: str) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be an ISO timestamp.")
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(f"{field} must include a timezone.")
    return parsed


def _available_as_of(row: dict, cutoff: datetime, *, label: str) -> bool:
    """Require both event occurrence and system knowledge to precede the cutoff."""
    event_at = _parse_time(row["event_at"], f"{label} event_at")
    retrieved_at = _parse_time(row["retrieved_at"], f"{label} retrieved_at")
    if event_at > cutoff or retrieved_at > cutoff:
        return False
    observed_at = row.get("observed_at")
    if observed_at is None:
        return False
    if _parse_time(observed_at, f"{label} observed_at") > cutoff:
        return False
    return True


def _usage_summary(facts: list[dict], player_id: str, as_of: str,
                   max_games: int = 3) -> dict:
    cutoff = _parse_time(as_of, "as_of")
    by_game: dict[tuple[int | None, int | None], dict[str, float]] = defaultdict(dict)
    game_event_times: dict[tuple[int | None, int | None], str] = {}
    for row in facts:
        if row.get("entity_id") != player_id or row.get("metric") not in USAGE_METRICS:
            continue
        if not _available_as_of(row, cutoff, label="usage fact"):
            continue
        event_at = row["event_at"]
        game_key = (row.get("season"), row.get("week"))
        previous_event_at = game_event_times.setdefault(game_key, event_at)
        if previous_event_at != event_at:
            raise ValueError(f"conflicting event timestamps for {player_id} game {game_key}")
        metric = row["metric"]
        try:
            value = float(row["value"])
        except (TypeError, ValueError) as exc:
            raise ValueError(f"usage metric {metric} must be numeric") from exc
        if not math.isfinite(value) or value < 0:
            raise ValueError(f"usage metric {metric} must be finite and non-negative")
        existing = by_game[game_key].get(metric)
        if existing is not None and existing != value:
            raise ValueError(
                f"conflicting usage values for {player_id} {game_key} {metric}"
            )
        by_game[game_key][metric] = value

    games = sorted(
        by_game.items(),
        key=lambda item: (item[0][0] or 0, item[0][1] or 0),
    )
    recent = games[-max_games:]
    metrics = sorted({metric for _, values in recent for metric in values})
    summary = {}
    for metric in metrics:
        values = [values[metric] for _, values in recent if metric in values]
        summary[metric] = {
            "recent_values": values,
            "mean": round(sum(values) / len(values), 2),
            "observations": len(values),
        }
    return {
        "games_observed": len(recent),
        "weeks": [key[1] for key, _ in recent],
        "metrics": summary,
        "limitations": [
            "Historical usage describes prior opportunity, not guaranteed future workload.",
            "Missing metrics are unknown; they are not treated as zero.",
            "Three-game windows are descriptive and may be too small for stable estimates.",
            "Both game event time and explicit source-observation and system-retrieval timestamps must precede the as-of cutoff.",
            "Rows without source-observation timestamps are excluded; retrieval time is never substituted for source observation time.",
        ],
    }


def build_opportunity_report(events: list[dict], usage_facts: list[dict], *,
                             as_of: str, max_games: int = 3) -> dict:
    """Find only explicitly linked replacements for confirmed-out players."""
    cutoff = _parse_time(as_of, "as_of")
    if max_games < 1:
        raise ValueError("max_games must be positive.")
    eligible_events = [
        event for event in events
        if _available_as_of(event, cutoff, label="event")
    ]

    injuries = [
        event for event in eligible_events
        if event["event_type"] == "injury_status"
        and event["status"] in INJURY_BLOCKING_STATUSES
        and event["entity_type"] == "player"
    ]
    promotions = [
        event for event in eligible_events
        if event["event_type"] == "depth_chart_change"
        and event["status"].lower() in {"promoted", "elevated", "moved_up"}
        and event["entity_type"] == "player"
    ]

    candidates = []
    unresolved = []
    for injury in injuries:
        position = injury["details"].get("position")
        linked = [
            promotion for promotion in promotions
            if promotion["team_id"] == injury["team_id"]
            and promotion.get("related_entity_id") == injury["entity_id"]
            and position
            and promotion["details"].get("position") == position
        ]
        if not linked:
            unresolved.append({
                "unavailable_player": injury["entity_name"],
                "team": injury["team_name"],
                "position": position,
                "reason": "No explicit same-team, same-position promotion linked to this player.",
            })
            continue
        for promotion in linked:
            candidates.append({
                "candidate_player": promotion["entity_name"],
                "candidate_player_id": promotion["entity_id"],
                "team": promotion["team_name"],
                "position": position,
                "unavailable_player": injury["entity_name"],
                "unavailable_player_id": injury["entity_id"],
                "injury_status": injury["status"],
                "injury_source_event": injury["event_id"],
                "promotion_source_event": promotion["event_id"],
                "historical_usage": _usage_summary(
                    usage_facts, promotion["entity_id"], as_of, max_games=max_games),
                "opportunity_status": "evidence_linked_candidate",
                "required_follow_up": [
                    "Confirm current official availability and inactive status.",
                    "Confirm the promotion remains current and no competing backfield/position-group move occurred.",
                    "Review pass protection, route participation, goal-line role and coaching comments.",
                    "Compare opponent matchup, game script, offensive line health and market context.",
                    "Compare all available waiver alternatives in the user's exact league and scoring settings.",
                ],
                "unresolved_tradeoffs": [
                    "A promotion does not guarantee a full workload.",
                    "Pass protection and receiving-role competence may limit snaps.",
                    "Multiple backs or teammates may absorb the vacated work.",
                    "A role change can improve one player's opportunity while reducing another player's usage.",
                ],
            })

    return {
        "as_of": as_of,
        "injury_events_reviewed": len(injuries),
        "promotion_events_reviewed": len(promotions),
        "replacement_candidates": candidates,
        "unresolved_injuries": unresolved,
        "coverage": {
            "explicit_replacement_links_found": len(candidates),
            "injuries_without_linked_replacement": len(unresolved),
            "historical_usage_available": sum(
                candidate["historical_usage"]["games_observed"] > 0 for candidate in candidates
            ),
        },
        "assessment_status": (
            "ready_for_human_review" if candidates and not unresolved
            else "incomplete_evidence"
        ),
        "guardrails": [
            "Only explicitly linked same-team, same-position promotions are treated as replacement candidates.",
            "Only injury statuses out, injured reserve or physically unable to perform initiate this replacement search.",
            "Questionable, doubtful and practice statuses do not prove an absence.",
            "Usage is historical evidence, not a future projection.",
            "No fantasy points, player rankings or win probabilities are calculated.",
            "No causal effects on quarterback, receiver, kicker or opposing defense are assumed without separately sourced links.",
            "An incomplete report is not a waiver or lineup recommendation.",
            "Event occurrence, source-observation and system-retrieval timestamps must all be no later than the as-of cutoff.",
        "Records without an explicit source-observation timestamp are excluded rather than treated as point-in-time verified.",
        ],
        "limitations": [
            "Requires normalized event records and historical player-game facts from authorized providers.",
            "Position mapping and related-player links must be supplied and verified by the adapter.",
            "This engine does not fetch live data or verify that a player is currently active.",
        ],
    }


def build_opportunity_report_from_warehouse(warehouse: Any, *, as_of: str,
                                            max_games: int = 3) -> dict:
    """Load as-of event/fact history from the append-only warehouse."""
    events = warehouse.list_events(as_of=as_of)
    facts = warehouse.list_facts()
    return build_opportunity_report(events, facts, as_of=as_of, max_games=max_games)
