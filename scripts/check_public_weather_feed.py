"""Live, read-only Open-Meteo stadium forecast smoke check."""
from __future__ import annotations

import sys
import time
from pathlib import Path
from datetime import datetime, timedelta, timezone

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
    last_error = None
    for attempt in range(2):
        try:
            forecast = OpenMeteoStadiumWeatherAdapter(timeout_seconds=45).fetch_kickoff_weather(
                stadium, kickoff
            )
            break
        except Exception as exc:
            last_error = type(exc).__name__
            if attempt == 0:
                time.sleep(2)
    else:
        raise SystemExit(
            "LIVE_SOURCE_ERROR source=open-meteo reason=retry-exhausted "
            f"error_type={last_error}"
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
