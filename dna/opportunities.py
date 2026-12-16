"""Traceable opportunity candidates from NFL events and impact links."""

from __future__ import annotations

from collections.abc import Iterable, Mapping

from .models import (
    EventKind,
    EvidenceRecord,
    ImpactLink,
    NFLSignal,
    OpportunityCandidate,
)

OPPORTUNITY_TRIGGER_KINDS = frozenset({
    EventKind.INJURY,
    EventKind.RETURN,
    EventKind.TRANSACTION,
    EventKind.ROLE_CHANGE,
    EventKind.UNDERPERFORMANCE,
    EventKind.COACHING_CHANGE,
})


def detect_opportunities(
    signals: Iterable[NFLSignal],
    impact_links: Iterable[ImpactLink],
    evidence_by_id: Mapping[str, EvidenceRecord],
) -> list[OpportunityCandidate]:
    """Build explainable, inferred beneficiaries from known events.

    Every candidate remains an inference even when its triggering event is
    verified. Missing evidence references fail closed instead of silently
    producing an unsupported recommendation.
    """
    signals_by_id = {signal.event_id: signal for signal in signals}
    candidates: list[OpportunityCandidate] = []

    for link in impact_links:
        signal = signals_by_id.get(link.event_id)
        if signal is None or signal.kind not in OPPORTUNITY_TRIGGER_KINDS:
            continue

        evidence_ids = tuple(dict.fromkeys((*signal.evidence_ids, *link.evidence_ids)))
        missing = [item for item in evidence_ids if item not in evidence_by_id]
        if missing:
            raise ValueError(f"missing evidence records for {link.event_id}: {', '.join(missing)}")

        evidence = tuple(evidence_by_id[item] for item in evidence_ids)
        candidates.append(OpportunityCandidate(
            trigger_event_id=signal.event_id,
            trigger_kind=signal.kind,
            player_name=link.beneficiary_name,
            team=link.beneficiary_team,
            relationship=link.relationship,
            rationale=link.rationale,
            evidence=evidence,
        ))

    return candidates
