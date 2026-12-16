"""D.N.A. fantasy-football intelligence foundation."""

from .data_ingestion import (
    IngestionConflict,
    IngestionResult,
    NFLDataAdapter,
    RawNFLUpdate,
    ingest_from_adapters,
    normalize_updates,
)
from .http_adapter import JsonFeedConfig, JsonRestNFLAdapter, ProviderRequestError
from .reliability import (
    HealthTrackedAdapter,
    RetryPolicy,
    SourceHealth,
    SourceHealthRegistry,
    SQLiteSourceHealthRegistry,
    SourceHealthState,
    retrying_transport,
)
from .monitoring import OperationalAlert, PollFailure, RefreshResult, build_alerts, refresh_adapters
from .alert_store import SQLiteAlertStore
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
from .providers.sportsdataio import SportsDataIOEndpoints, build_sportsdataio_adapter

__version__ = "0.1.0"

__all__ = [
    "SQLiteAlertStore",
    "OperationalAlert",
    "PollFailure",
    "RefreshResult",
    "build_alerts",
    "refresh_adapters",
    "EventKind",
    "EvidenceRecord",
    "EvidenceStatus",
    "ImpactLink",
    "NFLSignal",
    "OpportunityCandidate",
    "PlayerImpactEdge",
    "IngestionConflict",
    "IngestionResult",
    "NFLDataAdapter",
    "RawNFLUpdate",
    "JsonFeedConfig",
    "JsonRestNFLAdapter",
    "ProviderRequestError",
    "HealthTrackedAdapter",
    "RetryPolicy",
    "SourceHealth",
    "SourceHealthRegistry",
    "SQLiteSourceHealthRegistry",
    "SourceHealthState",
    "retrying_transport",
    "SportsDataIOEndpoints",
    "build_sportsdataio_adapter",
    "detect_opportunities",
    "ingest_from_adapters",
    "normalize_updates",
    "propagate_player_impacts",
]
