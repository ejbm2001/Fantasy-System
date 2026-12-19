"""Live per-game stadium weather join smoke check for the target NFL week."""
from __future__ import annotations

import os
import sys
from pathlib import Path
from datetime import datetime, timezone

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dna.market_feed import ESPNMarketAdapter
from dna.stadium_registry import NflStadiumRegistryAdapter
from dna.weather_feed import OpenMeteoStadiumWeatherAdapter
from dna.weather_orchestrator import fetch_week_weather


def main() -> int:
    now = datetime.now(timezone.utc)
    week = int(os.environ.get("DNA_NFL_WEEK", "16"))
    market = ESPNMarketAdapter(timeout_seconds=20).fetch_week(now.year, week)
    stadiums = NflStadiumRegistryAdapter(timeout_seconds=20).fetch_current_stadiums()
    batch = fetch_week_weather(
        market, stadiums, OpenMeteoStadiumWeatherAdapter(timeout_seconds=45), now=now
    )
    print(
        ("LIVE_SOURCE_OK" if batch.complete else "LIVE_SOURCE_PARTIAL") + " "
        f"source=open-meteo-game-weather-join season={market.season} week={week} "
        f"market_events={market.events_seen} stadium_teams={len(stadiums.records)} "
        f"pregame_games={batch.expected_games} forecasts={len(batch.forecasts)} "
        f"rejected={len(batch.rejected_events)} "
        f"retrieved_at={batch.retrieved_at.isoformat()} "
        f"evidence_status=inferred"
    )
    if batch.rejected_events:
        print("WEATHER_JOIN_REJECTIONS " + repr(batch.rejected_events[:10]))
    return 0 if batch.complete else 1


if __name__ == "__main__":
    raise SystemExit(main())
