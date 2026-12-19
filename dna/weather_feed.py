"""Read-only Open-Meteo hourly forecast adapter for NFL stadium weather.

Forecast values are model-derived evidence, never verified observations. The
caller supplies a stadium coordinate and the scheduled kickoff timestamp;
this module does not infer stadium location, roof state, or game schedule.
"""
from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import json
import time
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from .models import EvidenceRecord, EvidenceStatus

OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"
SOURCE_NAME = "open-meteo"


class WeatherFeedError(RuntimeError):
    """Raised when the forecast cannot safely answer the requested kickoff."""


def _https_get(url: str, timeout: float) -> str:
    request = Request(url, headers={
        "Accept": "application/json",
        "User-Agent": "DNA-Fantasy-Intelligence/0.1",
    })
    with urlopen(request, timeout=timeout) as response:
        if response.status != 200:
            raise WeatherFeedError(f"Open-Meteo returned HTTP {response.status}")
        return response.read().decode("utf-8")


@dataclass(frozen=True)
class StadiumLocation:
    stadium: str
    latitude: float
    longitude: float
    roof: str = "unknown"

    def __post_init__(self) -> None:
        if not self.stadium.strip():
            raise ValueError("stadium name is required")
        if not -90 <= self.latitude <= 90 or not -180 <= self.longitude <= 180:
            raise ValueError("stadium coordinates are outside valid ranges")
        if self.roof not in {"open", "closed", "retractable", "unknown"}:
            raise ValueError("roof must be open, closed, retractable, or unknown")


@dataclass(frozen=True)
class KickoffWeather:
    stadium: str
    kickoff_at: datetime
    forecast_for: datetime
    retrieved_at: datetime
    temperature_c: float
    precipitation_probability_pct: float | None
    precipitation_mm: float
    rain_mm: float
    snowfall_cm: float
    wind_speed_kmh: float
    wind_gusts_kmh: float
    weather_code: int
    roof: str
    evidence: EvidenceRecord

    @property
    def wind_speed_mph(self) -> float:
        return self.wind_speed_kmh * 0.621371

    @property
    def wind_gusts_mph(self) -> float:
        return self.wind_gusts_kmh * 0.621371

    @property
    def temperature_f(self) -> float:
        return self.temperature_c * 9 / 5 + 32


class OpenMeteoStadiumWeatherAdapter:
    """Fetch the hourly model forecast nearest the scheduled kickoff hour.

    A small bounded retry handles transient transport failures or truncated
    JSON responses. Schema and value errors are never retried or concealed.
    """

    def __init__(
        self,
        *,
        transport: Callable[[str, float], str] = _https_get,
        clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
        timeout_seconds: float = 15.0,
        max_kickoff_distance: timedelta = timedelta(minutes=60),
        max_attempts: int = 3,
        retry_backoff_seconds: float = 0.25,
        sleeper: Callable[[float], None] = time.sleep,
    ) -> None:
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        if max_kickoff_distance < timedelta(0):
            raise ValueError("max_kickoff_distance cannot be negative")
        if max_attempts < 1:
            raise ValueError("max_attempts must be positive")
        if retry_backoff_seconds < 0:
            raise ValueError("retry_backoff_seconds cannot be negative")
        self.transport = transport
        self.clock = clock
        self.timeout_seconds = timeout_seconds
        self.max_kickoff_distance = max_kickoff_distance
        self.max_attempts = max_attempts
        self.retry_backoff_seconds = retry_backoff_seconds
        self.sleeper = sleeper

    def _fetch_document(self, url: str) -> Mapping:
        last_error: Exception | None = None
        for attempt in range(self.max_attempts):
            try:
                payload = self.transport(url, self.timeout_seconds)
                document = json.loads(payload)
                if not isinstance(document, Mapping):
                    raise WeatherFeedError("Open-Meteo payload root must be an object")
                return document
            except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
                last_error = exc
                if attempt + 1 < self.max_attempts and self.retry_backoff_seconds:
                    self.sleeper(self.retry_backoff_seconds * (attempt + 1))
        raise WeatherFeedError(
            f"Open-Meteo request failed after {self.max_attempts} attempts"
        ) from last_error

    def fetch_kickoff_weather(
        self, stadium: StadiumLocation, kickoff_at: datetime
    ) -> KickoffWeather:
        if kickoff_at.tzinfo is None or kickoff_at.utcoffset() is None:
            raise ValueError("kickoff_at must be timezone-aware")
        now = self.clock()
        if now.tzinfo is None or now.utcoffset() is None:
            raise ValueError("adapter clock must be timezone-aware")
        now = now.astimezone(timezone.utc)
        kickoff = kickoff_at.astimezone(timezone.utc)
        if kickoff < now - timedelta(hours=1):
            raise WeatherFeedError("past kickoff requires a historical weather source")
        if kickoff > now + timedelta(days=16):
            raise WeatherFeedError("kickoff is outside Open-Meteo forecast horizon")

        params = urlencode({
            "latitude": f"{stadium.latitude:.5f}",
            "longitude": f"{stadium.longitude:.5f}",
            "hourly": ",".join((
                "temperature_2m", "precipitation_probability", "precipitation",
                "rain", "snowfall", "wind_speed_10m", "wind_gusts_10m",
                "weather_code",
            )),
            "timezone": "UTC",
            "forecast_days": "16",
        })
        document = self._fetch_document(f"{OPEN_METEO_URL}?{params}")
        hourly = document.get("hourly")
        if not isinstance(hourly, Mapping):
            raise WeatherFeedError("Open-Meteo hourly forecast is missing")
        required = (
            "time", "temperature_2m", "precipitation", "rain", "snowfall",
            "wind_speed_10m", "wind_gusts_10m", "weather_code",
        )
        if any(not isinstance(hourly.get(key), list) for key in required):
            raise WeatherFeedError("Open-Meteo hourly schema is incomplete")
        lengths = {len(hourly[key]) for key in required}
        if len(lengths) != 1 or not lengths or next(iter(lengths)) == 0:
            raise WeatherFeedError("Open-Meteo hourly arrays have inconsistent lengths")
        if "precipitation_probability" in hourly and not isinstance(
            hourly["precipitation_probability"], list
        ):
            raise WeatherFeedError("precipitation_probability must be an array")
        times = hourly["time"]
        parsed_times = []
        for raw in times:
            if not isinstance(raw, str):
                raise WeatherFeedError("forecast time entries must be strings")
            try:
                parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
                if parsed.tzinfo is None or parsed.utcoffset() is None:
                    parsed = parsed.replace(tzinfo=timezone.utc)
                parsed_times.append(parsed.astimezone(timezone.utc))
            except ValueError as exc:
                raise WeatherFeedError("forecast contains an invalid timestamp") from exc
        index = min(range(len(parsed_times)), key=lambda i: abs(parsed_times[i] - kickoff))
        forecast_for = parsed_times[index]
        if abs(forecast_for - kickoff) > self.max_kickoff_distance:
            raise WeatherFeedError("no hourly forecast close enough to kickoff")
        retrieved_at = now
        probability = hourly.get("precipitation_probability")
        probability_value = None if probability is None else self._number(
            probability[index], "precipitation_probability", minimum=0, maximum=100
        )
        code = self._number(hourly["weather_code"][index], "weather_code", minimum=0)
        if not code.is_integer():
            raise WeatherFeedError("weather_code must be an integer")
        evidence = EvidenceRecord(
            evidence_id=f"open-meteo-{stadium.latitude:.3f}-{stadium.longitude:.3f}-{forecast_for.isoformat()}",
            status=EvidenceStatus.INFERRED,
            source=SOURCE_NAME,
            retrieved_at=retrieved_at,
            statement=(
                f"Model forecast for {stadium.stadium} near kickoff "
                f"{kickoff.isoformat()}; model output is forecast evidence, not observation."
            ),
            source_url=OPEN_METEO_URL,
        )
        return KickoffWeather(
            stadium=stadium.stadium,
            kickoff_at=kickoff,
            forecast_for=forecast_for,
            retrieved_at=retrieved_at,
            temperature_c=self._number(hourly["temperature_2m"][index], "temperature_2m"),
            precipitation_probability_pct=probability_value,
            precipitation_mm=self._number(hourly["precipitation"][index], "precipitation", minimum=0),
            rain_mm=self._number(hourly["rain"][index], "rain", minimum=0),
            snowfall_cm=self._number(hourly["snowfall"][index], "snowfall", minimum=0),
            wind_speed_kmh=self._number(hourly["wind_speed_10m"][index], "wind_speed_10m", minimum=0),
            wind_gusts_kmh=self._number(hourly["wind_gusts_10m"][index], "wind_gusts_10m", minimum=0),
            weather_code=int(code),
            roof=stadium.roof,
            evidence=evidence,
        )

    @staticmethod
    def _number(value: object, field: str, *, minimum: float | None = None,
                maximum: float | None = None) -> float:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise WeatherFeedError(f"{field} must be numeric")
        result = float(value)
        if result != result or result in (float("inf"), float("-inf")):
            raise WeatherFeedError(f"{field} must be finite")
        if minimum is not None and result < minimum:
            raise WeatherFeedError(f"{field} is below its valid range")
        if maximum is not None and result > maximum:
            raise WeatherFeedError(f"{field} is above its valid range")
        return result
