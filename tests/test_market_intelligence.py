from datetime import UTC, datetime, timedelta
import pytest
from app.services.market_intelligence import MarketObservation, MarketState, assess_market_context

def rows(now):
    return [
        MarketObservation("opening", 44.5, "book-a", now, MarketState.VERIFIED),
        MarketObservation("current", 47.0, "book-a", now, MarketState.VERIFIED),
        MarketObservation("tickets", 42.0, "aggregator", now, MarketState.VERIFIED, 10000),
        MarketObservation("handle", 61.0, "aggregator", now, MarketState.VERIFIED, 10000),
    ]

def test_market_movement_and_handle_ticket_gap():
    now = datetime(2026, 12, 22, 12, tzinfo=UTC)
    result = assess_market_context(rows(now), market="total", as_of=now)
    assert result.available and result.movement == 2.5
    assert result.movement_direction == "up"
    assert result.handle_ticket_gap == 19
    assert result.signal == "handle_share_exceeds_ticket_share"
    assert result.calibrated is False

def test_stale_data_fails_closed():
    now = datetime(2026, 12, 22, 12, tzinfo=UTC)
    data = rows(now)
    data[1] = MarketObservation("current", 47, "book-a", now-timedelta(hours=7), MarketState.VERIFIED)
    result = assess_market_context(data, market="total", as_of=now)
    assert not result.available and "current" in result.unknown_fields

def test_duplicate_and_invalid_percentages_rejected():
    now = datetime(2026, 12, 22, 12, tzinfo=UTC)
    with pytest.raises(ValueError, match="duplicate"):
        assess_market_context(rows(now)+[rows(now)[0]], market="total", as_of=now)
    data = rows(now)
    data[2] = MarketObservation("tickets", 101, "aggregator", now, MarketState.VERIFIED)
    with pytest.raises(ValueError, match="between 0 and 100"):
        assess_market_context(data, market="total", as_of=now)

def test_clock_must_be_timezone_aware():
    with pytest.raises(ValueError, match="timezone-aware"):
        assess_market_context([], market="total", as_of=datetime(2026, 12, 22))
