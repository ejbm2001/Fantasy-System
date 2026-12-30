import dna

def test_reconciled_provider_and_shadow_apis_are_publicly_exported():
    required = (
        "NflverseInjuryFeedConfig",
        "YahooScheduleResult",
        "YahooFantasyScheduleClient",
        "NflverseContractsAdapter",
        "SQLiteContractHistoryStore",
        "NFLDataAdapter",
        "ValidatedFeedContract",
        "JsonRestNFLAdapter",
        "SQLiteSourceHealthRegistry",
        "NFLPollingRunner",
        "SQLiteAlertStore",
        "SportsDataIOEndpoints",
    )
    for name in required:
        assert name in dna.__all__
        assert getattr(dna, name) is not None
