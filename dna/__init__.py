"""D.N.A. football intelligence modules.

Pure analysis APIs are exposed here for integration into the application
orchestrator. They do not perform roster writes or imply calibrated forecasts.
"""

from .contracts import ContractAssessment, ContractEvent, ContractEventKind, assess_contract_event
from .contract_monitoring import (
    ContractChange,
    ContractChangeClass,
    ContractProductionReview,
    ContractSnapshot,
    UsageWindow,
    compare_contract_usage,
    detect_contract_change,
)
from .coaching_usage import (
    CoachingAssessment,
    CoachingSignal,
    UsageObservation,
    UsageTrend,
    analyze_usage_change,
    assess_coaching_signals,
)
from .competitive_urgency import (
    CompetitiveContext,
    CompetitiveUrgencyAssessment,
    InjuryReadiness,
    assess_competitive_urgency,
)
from .impact_graph import PlayerImpactEdge, propagate_player_impacts
from .market_feed import ESPNMarketAdapter, MarketFeedError, MarketFeedResult, NFLMarketLine
from .injury_decision import (
    InjuryDecisionAssessment,
    InjuryDecisionInput,
    WorkloadReadiness,
    assess_injury_decision,
)
from .injury_lineup_gate import (
    InjuryLineupGateResult,
    LineupProposal,
    gate_lineup_proposal,
)
from .models import (
    EvidenceRecord,
    EvidenceStatus,
    EventKind,
    ImpactLink,
    NFLSignal,
    OpportunityCandidate,
)
from .rookie_opportunity import (
    RookieOpportunityAssessment,
    RookieProfile,
    RookieRoleSignal,
    RookieUsageObservation,
    assess_eliminated_team_rookies,
)
from .snap_counts_feed import (
    NflverseSnapCountsAdapter,
    SnapCountRecord,
    SnapCountsResult,
)
from .snap_usage import SnapUsageTrend, build_snap_usage_trends
from .stadium_registry import (
    NflStadiumRegistryAdapter,
    StadiumRegistryRecord,
    StadiumRegistryResult,
)
from .team_motivation import TeamMotivationAssessment, assess_team_motivation
from .weather_orchestrator import (
    GameWeatherForecast,
    WeatherBatchResult,
    fetch_week_weather,
)
from .transaction_feed import (
    ESPNTransactionAdapter,
    NFLTransaction,
    TransactionFeedError,
    TransactionFeedResult,
)
from .usage_feed import UsageFeedContract, UsageFeedResult, normalize_usage_payload
from .weather_feed import (
    KickoffWeather,
    OpenMeteoStadiumWeatherAdapter,
    StadiumLocation,
    WeatherFeedError,
)
from .team_standings_feed import ESPNStandingsAdapter, NFLTeamStanding, TeamStandingsResult


from .nflverse_public import NflverseInjuryFeedConfig, NflverseInjuryReportAdapter
from .yahoo_schedule import (
    YahooMatchup, YahooScheduleParseError, YahooScheduleResult, parse_yahoo_team_matchups,
)
from .yahoo_api import YahooApiError, YahooFantasyScheduleClient
from .nflverse_contracts import (
    ContractHistoryRefresh, HistoricalContractRecord, NflverseContractsAdapter,
    SQLiteContractHistoryStore, refresh_contract_history,
)
from .data_ingestion import (
    IngestionConflict, IngestionResult, NFLDataAdapter, RawNFLUpdate,
    ingest_from_adapters, normalize_updates,
)
from .event_intelligence import (
    EventAssessment, PrioritizedOpportunity, assess_events, prioritize_opportunities,
)
from .opportunities import detect_opportunities
from .feed_contract import ValidatedFeedContract, load_feed_contract, validate_feed_contract_document
from .http_adapter import JsonFeedConfig, JsonRestNFLAdapter, ProviderRequestError
from .reliability import (
    HealthTrackedAdapter, RetryPolicy, SourceHealth, SourceHealthRegistry,
    SQLiteSourceHealthRegistry, SourceHealthState, retrying_transport,
)
from .monitoring import OperationalAlert, PollFailure, RefreshResult, build_alerts, refresh_adapters
from .alert_store import SQLiteAlertStore
from .polling import NFLPollingRunner, PollingCycle, SQLitePollingStateStore
from .providers.sportsdataio import SportsDataIOEndpoints, build_sportsdataio_adapter

__version__ = "0.1.0"

__all__ = [
    "CoachingAssessment",
    "CoachingSignal",
    "UsageObservation",
    "UsageTrend",
    "UsageFeedContract",
    "UsageFeedResult",
    "SnapCountRecord",
    "SnapCountsResult",
    "NflverseSnapCountsAdapter",
    "SnapUsageTrend",
    "ContractAssessment",
    "ContractChange",
    "ContractChangeClass",
    "ContractEvent",
    "ContractEventKind",
    "ContractProductionReview",
    "ContractSnapshot",
    "UsageWindow",
    "CompetitiveContext",
    "CompetitiveUrgencyAssessment",
    "ESPNMarketAdapter",
    "GameWeatherForecast",
    "MarketFeedError",
    "MarketFeedResult",
    "NFLMarketLine",
    "WeatherBatchResult",
    "fetch_week_weather",
    "ESPNTransactionAdapter",
    "NFLTransaction",
    "TransactionFeedError",
    "TransactionFeedResult",
    "EvidenceRecord",
    "EvidenceStatus",
    "ESPNStandingsAdapter",
    "EventKind",
    "ImpactLink",
    "InjuryDecisionAssessment",
    "InjuryDecisionInput",
    "InjuryLineupGateResult",
    "InjuryReadiness",
    "LineupProposal",
    "NFLSignal",
    "NFLTeamStanding",
    "OpportunityCandidate",
    "PlayerImpactEdge",
    "RookieOpportunityAssessment",
    "RookieProfile",
    "RookieRoleSignal",
    "RookieUsageObservation",
    "TeamMotivationAssessment",
    "NflStadiumRegistryAdapter",
    "StadiumRegistryRecord",
    "StadiumRegistryResult",
    "KickoffWeather",
    "OpenMeteoStadiumWeatherAdapter",
    "StadiumLocation",
    "WeatherFeedError",
    "TeamStandingsResult",
    "WorkloadReadiness",
    "analyze_usage_change",
    "assess_coaching_signals",
    "normalize_usage_payload",
    "build_snap_usage_trends",
    "assess_contract_event",
    "assess_competitive_urgency",
    "compare_contract_usage",
    "detect_contract_change",
    "assess_eliminated_team_rookies",
    "assess_injury_decision",
    "assess_team_motivation",
    "gate_lineup_proposal",
    "propagate_player_impacts",
]

__all__ += [
    "NflverseInjuryFeedConfig", "NflverseInjuryReportAdapter",
    "YahooMatchup", "YahooScheduleParseError", "YahooScheduleResult",
    "parse_yahoo_team_matchups", "YahooApiError", "YahooFantasyScheduleClient",
    "ContractHistoryRefresh", "HistoricalContractRecord", "NflverseContractsAdapter",
    "SQLiteContractHistoryStore", "refresh_contract_history",
    "IngestionConflict", "IngestionResult", "NFLDataAdapter", "RawNFLUpdate",
    "ingest_from_adapters", "normalize_updates",
    "EventAssessment", "PrioritizedOpportunity", "assess_events", "prioritize_opportunities",
    "detect_opportunities", "ValidatedFeedContract", "load_feed_contract",
    "validate_feed_contract_document", "JsonFeedConfig", "JsonRestNFLAdapter",
    "ProviderRequestError", "HealthTrackedAdapter", "RetryPolicy", "SourceHealth",
    "SourceHealthRegistry", "SQLiteSourceHealthRegistry", "SourceHealthState",
    "retrying_transport", "OperationalAlert", "PollFailure", "RefreshResult",
    "build_alerts", "refresh_adapters", "SQLiteAlertStore", "NFLPollingRunner",
    "PollingCycle", "SQLitePollingStateStore", "SportsDataIOEndpoints",
    "build_sportsdataio_adapter",
]
