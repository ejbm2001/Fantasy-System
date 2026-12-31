"""Player-to-Team Cascade Engine for D.N.A.

Models sourced, directional effects across player, unit, offense, defense and
opponent entities. It maps causal hypotheses for human review; it does not
assign fantasy points or win-probability deltas.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Literal

NodeKind = Literal["player", "position_group", "offense", "defense", "special_teams", "opponent", "team"]
Effect = Literal["positive", "negative", "neutral", "unknown"]
EvidenceStatus = Literal["verified", "projected", "assumption", "unknown"]
Propagation = Literal["direct", "downstream"]


@dataclass(frozen=True)
class CascadeNode:
    entity_id: str
    name: str
    kind: NodeKind
    team: str
    fantasy_relevance: str | None = None


@dataclass(frozen=True)
class CascadeLink:
    source_id: str
    target_id: str
    mechanism: str
    effect: Effect
    status: EvidenceStatus
    propagation: Propagation = "direct"
    source: str | None = None
    observed_at: str | None = None
    confidence: float | None = None
    caveat: str | None = None

    def validate(self) -> None:
        if not self.source_id.strip() or not self.target_id.strip() or not self.mechanism.strip():
            raise ValueError("Cascade link endpoints and mechanism are required.")
        if self.source_id == self.target_id:
            raise ValueError("A cascade link cannot target its own source node.")
        if self.effect not in ("positive", "negative", "neutral", "unknown"):
            raise ValueError("Unsupported cascade effect.")
        if self.status not in ("verified", "projected", "assumption", "unknown"):
            raise ValueError("Unsupported cascade evidence status.")
        if self.propagation not in ("direct", "downstream"):
            raise ValueError("Unsupported cascade propagation type.")
        if self.status == "verified" and not self.source:
            raise ValueError("Verified cascade links must identify a source.")
        if self.status == "verified" and not self.observed_at:
            raise ValueError("Verified cascade links must include source observed_at.")
        if self.confidence is not None and not 0 <= self.confidence <= 1:
            raise ValueError("Confidence must be between 0 and 1.")
        if self.observed_at:
            parsed = datetime.fromisoformat(self.observed_at.replace("Z", "+00:00"))
            if parsed.tzinfo is None:
                raise ValueError("observed_at must include a timezone.")


@dataclass(frozen=True)
class CascadeAssessment:
    root_entity_id: str
    event: str
    event_at: str
    nodes: tuple[CascadeNode, ...]
    links: tuple[CascadeLink, ...]
    scenario: str | None = None


def build_cascade_report(assessment: CascadeAssessment, *, as_of: str | None = None) -> dict:
    """Validate a directed acyclic impact graph and report reachable effects.

    When an as-of cutoff is supplied, verified evidence must have been observed
    no later than that cutoff. Unverified scenario links remain visibly labeled.
    """
    if not assessment.root_entity_id.strip() or not assessment.event.strip():
        raise ValueError("Cascade root entity and event are required.")
    event_time = datetime.fromisoformat(assessment.event_at.replace("Z", "+00:00"))
    if event_time.tzinfo is None:
        raise ValueError("event_at must include a timezone.")
    cutoff = None
    if as_of is not None:
        cutoff = datetime.fromisoformat(as_of.replace("Z", "+00:00"))
        if cutoff.tzinfo is None:
            raise ValueError("as_of must include a timezone.")
        if event_time > cutoff:
            raise ValueError("Cascade event cannot occur after the as-of cutoff.")

    by_id: dict[str, CascadeNode] = {}
    for node in assessment.nodes:
        if not node.entity_id.strip() or not node.name.strip() or not node.team.strip():
            raise ValueError("Every cascade node needs an ID, name and team.")
        if node.kind not in ("player", "position_group", "offense", "defense", "special_teams", "opponent", "team"):
            raise ValueError("Unsupported cascade node kind.")
        if node.entity_id in by_id:
            raise ValueError(f"Duplicate cascade node ID: {node.entity_id}")
        by_id[node.entity_id] = node

    if assessment.root_entity_id not in by_id:
        raise ValueError("Cascade root entity is missing from nodes.")

    adjacency: dict[str, list[CascadeLink]] = {key: [] for key in by_id}
    indegree = {key: 0 for key in by_id}
    for link in assessment.links:
        link.validate()
        if cutoff is not None and link.status == "verified":
            observed = datetime.fromisoformat(link.observed_at.replace("Z", "+00:00"))
            if observed.tzinfo is None:
                raise ValueError("Verified cascade observed_at must include a timezone.")
            if observed > cutoff:
                raise ValueError("Verified cascade evidence is after the as-of cutoff.")
        if link.source_id not in by_id or link.target_id not in by_id:
            raise ValueError("Every cascade link must reference existing nodes.")
        adjacency[link.source_id].append(link)
        indegree[link.target_id] += 1

    # Reject cycles so downstream impact cannot loop or be counted recursively.
    queue = [key for key, degree in indegree.items() if degree == 0]
    visited = 0
    while queue:
        current = queue.pop()
        visited += 1
        for link in adjacency[current]:
            indegree[link.target_id] -= 1
            if indegree[link.target_id] == 0:
                queue.append(link.target_id)
    if visited != len(by_id):
        raise ValueError("Cascade graph must be acyclic.")

    # Traverse only effects reachable from the triggering entity.
    reachable: set[str] = {assessment.root_entity_id}
    ordered_links: list[CascadeLink] = []
    queue = [assessment.root_entity_id]
    while queue:
        current = queue.pop(0)
        for link in adjacency[current]:
            ordered_links.append(link)
            if link.target_id not in reachable:
                reachable.add(link.target_id)
                queue.append(link.target_id)

    impacts = []
    for link in ordered_links:
        item = asdict(link)
        item["source_entity"] = asdict(by_id[link.source_id])
        item["target_entity"] = asdict(by_id[link.target_id])
        impacts.append(item)

    reached_nodes = [asdict(by_id[key]) for key in by_id if key in reachable and key != assessment.root_entity_id]
    direct_count = sum(link.propagation == "direct" for link in ordered_links)
    downstream_count = sum(link.propagation == "downstream" for link in ordered_links)
    unknowns = [asdict(link) for link in ordered_links if link.status == "unknown" or link.effect == "unknown"]
    assumptions = [asdict(link) for link in ordered_links if link.status in ("assumption", "projected")]

    return {
        "root_entity": asdict(by_id[assessment.root_entity_id]),
        "event": assessment.event,
        "event_at": assessment.event_at,
        "scenario": assessment.scenario,
        "impacted_entities": reached_nodes,
        "impact_links": impacts,
        "coverage": {
            "reachable_entity_count": len(reached_nodes),
            "direct_link_count": direct_count,
            "downstream_link_count": downstream_count,
            "unreachable_nodes": [asdict(node) for key, node in by_id.items() if key not in reachable],
        },
        "explicit_unknowns": unknowns,
        "assumptions_and_projections": assumptions,
        "assessment_status": "ready_for_human_review" if ordered_links else "incomplete_evidence",
        "guardrails": [
            "A graph edge represents a sourced or labeled hypothesis, not proven causation.",
            "Keep direct and downstream effects distinct; do not double-count the same player opportunity.",
            "An injury to one player can benefit a teammate while harming another unit or the team overall.",
            "Evaluate pass protection, blocking, defensive attention, play-calling, replacement skill and role fit.",
            "Trace both offensive and defensive consequences, including opponent pressure, turnovers and special-teams context when evidenced.",
            "Unknown, projected and assumed links must remain visibly distinct from verified observations.",
            "Do not convert link counts, confidence values or directional labels into fantasy points or win probability.",
            "Refresh the graph after official injury, inactive, depth-chart, transaction or role updates.",
        ],
        "limitations": [
            "The engine evaluates caller-supplied graph evidence and does not fetch live data.",
            "Reachability means a modeled relationship exists; it does not prove the effect will occur.",
            "A human reviewer must assess magnitude, timing, overlap and alternative explanations.",
        ],
    }
