"""D.N.A. fantasy-football intelligence foundation."""

from .contracts import ContractAssessment, ContractEvent, ContractEventKind, assess_contract_event
from .competitive_urgency import (
    CompetitiveContext, CompetitiveUrgencyAssessment, InjuryReadiness,
    assess_competitive_urgency,
)
from .injury_decision import InjuryDecisionAssessment, InjuryDecisionInput, WorkloadReadiness, assess_injury_decision
from .injury_lineup_gate import InjuryLineupGateResult, LineupProposal, gate_lineup_proposal
from .nflverse_public import NflverseInjuryFeedConfig, NflverseInjuryReportAdapter
from .yahoo_schedule import YahooMatchup, YahooScheduleParseError, YahooScheduleResult, parse_yahoo_team_matchups
from .yahoo_api import YahooApiError, YahooFantasyScheduleClient
from .nflverse_contracts import (
    ContractHistoryRefresh, HistoricalContractRecord, NflverseContractsAdapter,
    SQLiteContractHistoryStore, refresh_contract_history,
)
from .contract_monitoring import (
    ContractChange, ContractChangeClass, ContractProductionReview, ContractSnapshot,
    UsageWindow, compare_contract_usage, detect_contract_change,
)
from .data_ingestion import (
    IngestionConflict, IngestionResult, NFLDataAdapter, RawNFLUpdate,
    ingest_from_adapters, normalize_updates,
)
from .usage_feed import UsageFeedContract, UsageFeedResult, normalize_usage_payload
from .coaching_usage import (
    CoachingAssessment, CoachingSignal, UsageObservation, UsageTrend,
    analyze_usage_change, assess_coaching_signals,
)
from .event_intelligence import (
    EventAssessment, PrioritizedOpportunity, assess_events, prioritize_opportunities,
)
from .feed_contract import ValidatedFeedContract, load_feed_contract, validate_feed_contract_document
from .http_adapter import JsonFeedConfig, JsonRestNFLAdapter, ProviderRequestError
from .reliability import (
    HealthTrackedAdapter, RetryPolicy, SourceHealth, SourceHealthRegistry,
    SQLiteSourceHealthRegistry, SourceHealthState, retrying_transport,
)
from .monitoring import OperationalAlert, PollFailure, RefreshResult, build_alerts, refresh_adapters
from .alert_store import SQLiteAlertStore
from .polling import NFLPollingRunner, PollingCycle, SQLitePollingStateStore
from .impact_graph import PlayerImpactEdge, propagate_player_impacts
from .models import (
    EventKind, EvidenceRecord, EvidenceStatus, ImpactLink, NFLSignal, OpportunityCandidate,
)
from .opportunities import detect_opportunities
from .rookie_opportunity import (
    RookieOpportunityAssessment, RookieProfile, RookieRoleSignal,
    RookieUsageObservation, assess_eliminated_team_rookies,
)
from .providers.sportsdataio import SportsDataIOEndpoints, build_sportsdataio_adapter

__version__ = "0.1.0"

__all__ = [
    "ContractAssessment", "ContractEvent", "ContractEventKind", "assess_contract_event",
    "CompetitiveContext", "CompetitiveUrgencyAssessment", "InjuryReadiness",
    "assess_competitive_urgency",
    "InjuryDecisionAssessment", "InjuryDecisionInput", "WorkloadReadiness", "assess_injury_decision",
    "InjuryLineupGateResult", "LineupProposal", "gate_lineup_proposal",
    "NflverseInjuryFeedConfig", "NflverseInjuryReportAdapter",
    "YahooMatchup", "YahooScheduleParseError", "YahooScheduleResult", "parse_yahoo_team_matchups",
    "YahooApiError", "YahooFantasyScheduleClient",
    "HistoricalContractRecord", "NflverseContractsAdapter",
    "ContractChange", "ContractChangeClass", "ContractProductionReview", "ContractSnapshot",
    "UsageWindow", "compare_contract_usage", "detect_contract_change",
    "SQLiteAlertStore", "NFLPollingRunner", "PollingCycle", "SQLitePollingStateStore",
    "OperationalAlert", "PollFailure", "RefreshResult", "build_alerts", "refresh_adapters",
    "EventKind", "EvidenceRecord", "EvidenceStatus", "ImpactLink", "NFLSignal",
    "OpportunityCandidate", "PlayerImpactEdge", "IngestionConflict", "IngestionResult",
    "NFLDataAdapter", "RawNFLUpdate", "JsonFeedConfig", "JsonRestNFLAdapter",
    "ProviderRequestError", "HealthTrackedAdapter", "RetryPolicy", "SourceHealth",
    "SourceHealthRegistry", "SQLiteSourceHealthRegistry", "SourceHealthState",
    "retrying_transport", "SportsDataIOEndpoints", "build_sportsdataio_adapter",
    "ValidatedFeedContract", "load_feed_contract", "validate_feed_contract_document",
    "detect_opportunities", "ingest_from_adapters", "normalize_updates",
    "RookieProfile", "RookieUsageObservation", "RookieRoleSignal",
    "RookieOpportunityAssessment", "assess_eliminated_team_rookies",
    "propagate_player_impacts", "EventAssessment", "PrioritizedOpportunity",
    "assess_events", "prioritize_opportunities", "UsageObservation", "UsageTrend",
    "CoachingSignal", "CoachingAssessment", "analyze_usage_change",
    "assess_coaching_signals", "UsageFeedContract", "UsageFeedResult", "normalize_usage_payload",
]
