"""D.N.A. fantasy-football intelligence foundation."""

from .impact_graph import PlayerImpactEdge, propagate_player_impacts
from .models import (
    EventKind,
    EvidenceRecord,
    EvidenceStatus,
    ImpactLink,
    NFLSignal,
    OpportunityCandidate,
)
from .opportunities import detect_opportunities

__version__ = "0.1.0"

__all__ = [
    "EventKind",
    "EvidenceRecord",
    "EvidenceStatus",
    "ImpactLink",
    "NFLSignal",
    "OpportunityCandidate",
    "PlayerImpactEdge",
    "detect_opportunities",
    "propagate_player_impacts",
]
