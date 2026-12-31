"""Compose confirmed injury replacements with sourced team-impact cascades.

This adapter joins two existing evidence engines. It does not invent edges,
workload changes, fantasy points, projections or matchup win-probability deltas.
"""
from __future__ import annotations

from datetime import datetime
from collections.abc import Iterable

from .opportunity_engine import build_opportunity_report
from .player_team_cascade import CascadeAssessment, build_cascade_report

CONFIRMED_ABSENCE_STATUSES = {
    "out", "injured_reserve", "physically_unable_to_perform",
}


def _as_of_eligible_injuries(events: Iterable[dict], as_of: str) -> dict[str, dict]:
    cutoff = datetime.fromisoformat(as_of.replace("Z", "+00:00"))
    if cutoff.tzinfo is None:
        raise ValueError("as_of must include a timezone.")
    eligible: dict[str, dict] = {}
    for event in events:
        if (
            event.get("event_type") != "injury_status"
            or event.get("entity_type") != "player"
            or event.get("status") not in CONFIRMED_ABSENCE_STATUSES
        ):
            continue
        source_observed_at = event.get("observed_at")
        if not source_observed_at:
            continue
        observed = datetime.fromisoformat(source_observed_at.replace("Z", "+00:00"))
        retrieved = datetime.fromisoformat(event["retrieved_at"].replace("Z", "+00:00"))
        if observed.tzinfo is None or retrieved.tzinfo is None:
            raise ValueError("Injury observation and retrieval timestamps must include timezones.")
        if observed <= retrieved <= cutoff:
            eligible[event["entity_id"]] = event
    return eligible


def build_injury_domino_report(
    events: list[dict],
    usage_facts: list[dict],
    cascade_assessments: tuple[CascadeAssessment, ...],
    *,
    as_of: str,
    max_games: int = 3,
) -> dict:
    """Join explicit replacement candidates to cascades rooted at the injured player.

    A chain is accepted only when:
    - the injured player is confirmed unavailable as of the report timestamp;
    - the opportunity engine found an explicitly linked same-team/position promotion;
    - a caller-supplied cascade is rooted at that injured player's canonical ID; and
    - the promoted candidate is reachable in that cascade graph.

    Every downstream edge retains its own evidence status, source and caveat.
    """
    opportunity = build_opportunity_report(
        events, usage_facts, as_of=as_of, max_games=max_games
    )
    injuries = _as_of_eligible_injuries(events, as_of)
    candidates_by_injury: dict[str, list[dict]] = {}
    for candidate in opportunity["replacement_candidates"]:
        candidates_by_injury.setdefault(
            candidate["unavailable_player_id"], []
        ).append(candidate)

    joined_chains: list[dict] = []
    unmatched_roots: list[dict] = []
    cascaded_candidate_ids: set[str] = set()
    for assessment in cascade_assessments:
        injury = injuries.get(assessment.root_entity_id)
        if injury is None:
            unmatched_roots.append({
                "root_entity_id": assessment.root_entity_id,
                "reason": "Cascade root is not a confirmed-out player as of this report.",
            })
            continue
        cascade = build_cascade_report(assessment, as_of=as_of)
        reachable_ids = {
            node["entity_id"] for node in cascade["impacted_entities"]
        }
        matched_candidates = [
            candidate for candidate in candidates_by_injury.get(
                assessment.root_entity_id, []
            )
            if candidate["candidate_player_id"] in reachable_ids
        ]
        if not matched_candidates:
            unmatched_roots.append({
                "root_entity_id": assessment.root_entity_id,
                "unavailable_player": injury["entity_name"],
                "reason": (
                    "No explicitly promoted replacement candidate is reachable "
                    "from this injury's cascade root."
                ),
            })
            continue
        for candidate in matched_candidates:
            cascaded_candidate_ids.add(candidate["candidate_player_id"])
            joined_chains.append({
                "unavailable_player_id": assessment.root_entity_id,
                "unavailable_player": injury["entity_name"],
                "replacement_candidate": candidate,
                "cascade": cascade,
                "downstream_entities": cascade["impacted_entities"],
                "explicit_unknowns": cascade["explicit_unknowns"],
                "assumptions_and_projections": cascade["assumptions_and_projections"],
            })

    candidates_without_cascade = [
        candidate for candidate in opportunity["replacement_candidates"]
        if candidate["candidate_player_id"] not in cascaded_candidate_ids
    ]
    complete = (
        opportunity["assessment_status"] == "ready_for_human_review"
        and bool(joined_chains)
        and not unmatched_roots
        and not candidates_without_cascade
    )
    return {
        "as_of": as_of,
        "opportunity_assessment": opportunity,
        "joined_injury_domino_chains": joined_chains,
        "unmatched_cascade_roots": unmatched_roots,
        "replacement_candidates_without_cascade": candidates_without_cascade,
        "coverage": {
            "joined_chain_count": len(joined_chains),
            "unmatched_cascade_root_count": len(unmatched_roots),
            "replacement_candidates_without_cascade": len(candidates_without_cascade),
        },
        "assessment_status": (
            "ready_for_human_review" if complete else "incomplete_evidence"
        ),
        "guardrails": [
            "A cascade is joined only to the same canonical injured-player ID.",
            "A promoted replacement must be reachable in the supplied cascade graph.",
            "All direct and downstream effects retain their original evidence labels.",
            "Missing or unlinked effects remain unknown; the adapter never fabricates causal edges.",
            "A positive replacement opportunity can coexist with negative teammate or opponent effects.",
            "No fantasy points, player rankings, future workload or matchup win probability are calculated.",
            "An incomplete chain is not a waiver, trade or lineup recommendation.",
        ],
        "limitations": [
            "Caller-supplied cascade links must be independently sourced or explicitly labeled as assumptions/projections.",
            "The adapter does not fetch live injury, depth-chart, usage, weather, market or opponent data.",
            "Injury roots without explicit source-observation timestamps are excluded; retrieval timestamps do not prove when the source observed the event.",
            "Magnitude, timing, role competition and alternative explanations require separate analysis.",
        ],
    }
