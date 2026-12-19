"""Live, read-only Open-Meteo API smoke check (no API key required)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dna.weather_feed import OpenMeteoStadiumWeatherAdapter, StadiumLocation


def main() -> int:
    now = datetime.now(timezone.utc)
    kickoff = (now + timedelta(days=1)).replace(minute=0, second=0, microsecond=0)
    # Lincoln Financial Field coordinates; smoke check only, not a game schedule.
    stadium = StadiumLocation(
        "Lincoln Financial Field", latitude=39.9008, longitude=-75.1675,
        roof="open",
    )
    forecast = OpenMeteoStadiumWeatherAdapter(timeout_seconds=20).fetch_kickoff_weather(
        stadium, kickoff
    )
    print(
        "LIVE_SOURCE_OK "
        f"source={forecast.evidence.source} "
        f"stadium={forecast.stadium!r} "
        f"kickoff={forecast.kickoff_at.isoformat()} "
        f"forecast_for={forecast.forecast_for.isoformat()} "
        f"retrieved_at={forecast.retrieved_at.isoformat()} "
        f"temperature_f={forecast.temperature_f:.1f} "
        f"wind_mph={forecast.wind_speed_mph:.1f} "
        f"gust_mph={forecast.wind_gusts_mph:.1f} "
        f"precipitation_mm={forecast.precipitation_mm:.2f} "
        f"evidence_status={forecast.evidence.status.value}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
