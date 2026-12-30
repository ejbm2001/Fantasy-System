"""Multi-hop player impact graph for injury and role-change cascades.

The graph discovers possible downstream beneficiaries while preserving the
entire evidence trail. It never converts a chain into a fantasy projection.
"""
from __future__ import annotations

from collections import deque
from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from .models import (
    EvidenceRecord,
    EvidenceStatus,
    NFLSignal,
    OpportunityCandidate,
)


@dataclass(frozen=True)
class PlayerImpactEdge:
    """A directional, evidence-backed relationship between two players."""

    source_player: str
    source_team: str
    beneficiary_player: str
    beneficiary_team: str
    relationship: str
    rationale: str
    evidence_ids: tuple[str, ...]

    def __post_init__(self) -> None:
        required = (
            self.source_player, self.source_team, self.beneficiary_player,
            self.beneficiary_team, self.relationship, self.rationale,
        )
        if not all(value.strip() for value in required):
            raise ValueError("impact edge identity and rationale fields are required")
        if not self.evidence_ids:
            raise ValueError("impact edge must reference evidence")


def _key(player: str, team: str) -> tuple[str, str]:
    return player.strip().casefold(), team.strip().casefold()


def propagate_player_impacts(
    signal: NFLSignal,
    edges: Iterable[PlayerImpactEdge],
    evidence_by_id: Mapping[str, EvidenceRecord],
    *,
    max_depth: int = 3,
) -> list[OpportunityCandidate]:
    """Return direct and cascading beneficiaries of a triggering NFL event.

    Paths are traversed breadth-first and bounded by max_depth. Cycles are
    ignored. Every candidate is explicitly inferred; a verified trigger does
    not make a downstream role change a verified fact.
    """
    if max_depth < 1:
        raise ValueError("max_depth must be at least 1")

    adjacency: dict[tuple[str, str], list[PlayerImpactEdge]] = {}
    for edge in edges:
        adjacency.setdefault(_key(edge.source_player, edge.source_team), []).append(edge)

    initial_evidence = tuple(signal.evidence_ids)
    missing_initial = [item for item in initial_evidence if item not in evidence_by_id]
    if missing_initial:
        raise ValueError(
            f"missing trigger evidence for {signal.event_id}: {', '.join(missing_initial)}"
        )

    queue = deque([(
        _key(signal.player_name, signal.team),
        0,
        initial_evidence,
        (),
        frozenset({_key(signal.player_name, signal.team)}),
    )])
    candidates: list[OpportunityCandidate] = []
    emitted: set[tuple[str, str]] = set()

    while queue:
        current, depth, path_evidence, relationships, visited = queue.popleft()
        if depth >= max_depth:
            continue

        for edge in adjacency.get(current, ()):
            beneficiary = _key(edge.beneficiary_player, edge.beneficiary_team)
            if beneficiary in visited:
                continue

            evidence_ids = tuple(dict.fromkeys((*path_evidence, *edge.evidence_ids)))
            missing = [item for item in evidence_ids if item not in evidence_by_id]
            if missing:
                raise ValueError(
                    f"missing evidence records for {edge.beneficiary_player}: "
                    f"{', '.join(missing)}"
                )

            next_relationships = (*relationships, edge.relationship)
            path_label = " -> ".join(next_relationships)
            evidence = tuple(evidence_by_id[item] for item in evidence_ids)
            rationale = edge.rationale
            if len(next_relationships) > 1:
                rationale = f"Cascading impact ({path_label}): {rationale}"

            if beneficiary not in emitted:
                candidates.append(OpportunityCandidate(
                    trigger_event_id=signal.event_id,
                    trigger_kind=signal.kind,
                    player_name=edge.beneficiary_player,
                    team=edge.beneficiary_team,
                    relationship=path_label,
                    rationale=rationale,
                    evidence=evidence,
                    conclusion_status=EvidenceStatus.INFERRED,
                ))
                emitted.add(beneficiary)

            queue.append((
                beneficiary,
                depth + 1,
                evidence_ids,
                next_relationships,
                visited | {beneficiary},
            ))

    return candidates
