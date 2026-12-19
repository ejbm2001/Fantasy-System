import json
import unittest
from datetime import datetime, timedelta, timezone

from dna.models import EvidenceStatus
from dna.weather_feed import (
    KickoffWeather,
    OpenMeteoStadiumWeatherAdapter,
    StadiumLocation,
    WeatherFeedError,
)

NOW = datetime(2026, 12, 19, 12, tzinfo=timezone.utc)
STADIUM = StadiumLocation("Test Stadium", 40.0, -75.0, roof="open")


def payload():
    return json.dumps({
        "hourly": {
            "time": ["2026-12-20T15:00", "2026-12-20T16:00"],
            "temperature_2m": [2.0, 1.0],
            "precipitation_probability": [40, 60],
            "precipitation": [0.2, 1.0],
            "rain": [0.2, 1.0],
            "snowfall": [0.0, 0.0],
            "wind_speed_10m": [24.0, 28.0],
            "wind_gusts_10m": [40.0, 45.0],
            "weather_code": [61, 71],
        }
    })


class OpenMeteoWeatherTests(unittest.TestCase):
    def adapter(self, body=None):
        calls = []
        instance = OpenMeteoStadiumWeatherAdapter(
            transport=lambda url, timeout: calls.append((url, timeout)) or (body or payload()),
            clock=lambda: NOW,
        )
        return instance, calls

    def test_fetches_hourly_weather_near_kickoff_and_marks_inferred(self):
        adapter, calls = self.adapter()
        result = adapter.fetch_kickoff_weather(
            STADIUM, datetime(2026, 12, 20, 15, 30, tzinfo=timezone.utc)
        )
        self.assertIsInstance(result, KickoffWeather)
        self.assertEqual(len(calls), 1)
        self.assertIn("precipitation_probability", calls[0][0])
        self.assertEqual(result.temperature_c, 2.0)
        self.assertAlmostEqual(result.wind_speed_mph, 14.912904)
        self.assertAlmostEqual(result.wind_gusts_mph, 24.85484)
        self.assertEqual(result.roof, "open")
        self.assertEqual(result.evidence.status, EvidenceStatus.INFERRED)
        self.assertEqual(result.forecast_for.hour, 15)

    def test_rejects_naive_kickoff(self):
        adapter, _ = self.adapter()
        with self.assertRaisesRegex(ValueError, "timezone-aware"):
            adapter.fetch_kickoff_weather(STADIUM, datetime(2026, 12, 20, 15))

    def test_rejects_past_kickoff_without_historical_source(self):
        adapter, _ = self.adapter()
        with self.assertRaisesRegex(WeatherFeedError, "historical"):
            adapter.fetch_kickoff_weather(
                STADIUM, datetime(2026, 12, 18, 15, tzinfo=timezone.utc)
            )

    def test_rejects_kickoff_outside_forecast_horizon(self):
        adapter, _ = self.adapter()
        with self.assertRaisesRegex(WeatherFeedError, "horizon"):
            adapter.fetch_kickoff_weather(
                STADIUM, NOW + timedelta(days=17)
            )

    def test_rejects_incomplete_hourly_schema(self):
        adapter, _ = self.adapter(json.dumps({"hourly": {"time": []}}))
        with self.assertRaisesRegex(WeatherFeedError, "schema"):
            adapter.fetch_kickoff_weather(
                STADIUM, datetime(2026, 12, 20, 15, tzinfo=timezone.utc)
            )

    def test_rejects_misaligned_hourly_arrays(self):
        document = json.loads(payload())
        document["hourly"]["rain"] = [0.2]
        adapter, _ = self.adapter(json.dumps(document))
        with self.assertRaisesRegex(WeatherFeedError, "inconsistent"):
            adapter.fetch_kickoff_weather(
                STADIUM, datetime(2026, 12, 20, 15, tzinfo=timezone.utc)
            )

    def test_rejects_hourly_forecast_too_far_from_kickoff(self):
        adapter, _ = self.adapter()
        adapter.max_kickoff_distance = timedelta(minutes=5)
        with self.assertRaisesRegex(WeatherFeedError, "close enough"):
            adapter.fetch_kickoff_weather(
                STADIUM, datetime(2026, 12, 20, 15, 30, tzinfo=timezone.utc)
            )

    def test_rejects_invalid_numeric_values(self):
        document = json.loads(payload())
        document["hourly"]["wind_speed_10m"][0] = -1
        adapter, _ = self.adapter(json.dumps(document))
        with self.assertRaisesRegex(WeatherFeedError, "valid range"):
            adapter.fetch_kickoff_weather(
                STADIUM, datetime(2026, 12, 20, 15, tzinfo=timezone.utc)
            )


    def test_retries_transient_transport_failure_and_succeeds(self):
        calls = []
        def flaky_transport(url, timeout):
            calls.append(url)
            if len(calls) == 1:
                raise OSError("temporary connection reset")
            return payload()
        adapter = OpenMeteoStadiumWeatherAdapter(
            transport=flaky_transport,
            clock=lambda: NOW,
            sleeper=lambda delay: None,
        )
        result = adapter.fetch_kickoff_weather(
            STADIUM, datetime(2026, 12, 20, 15, tzinfo=timezone.utc)
        )
        self.assertEqual(len(calls), 2)
        self.assertEqual(result.stadium, "Test Stadium")

    def test_retries_truncated_json_and_succeeds(self):
        calls = []
        def flaky_transport(url, timeout):
            calls.append(url)
            return "{truncated" if len(calls) == 1 else payload()
        adapter = OpenMeteoStadiumWeatherAdapter(
            transport=flaky_transport,
            clock=lambda: NOW,
            sleeper=lambda delay: None,
        )
        result = adapter.fetch_kickoff_weather(
            STADIUM, datetime(2026, 12, 20, 15, tzinfo=timezone.utc)
        )
        self.assertEqual(len(calls), 2)
        self.assertEqual(result.weather_code, 61)

    def test_exhausted_transient_retries_fail_closed(self):
        calls = []
        def broken_transport(url, timeout):
            calls.append(url)
            raise OSError("service unavailable")
        adapter = OpenMeteoStadiumWeatherAdapter(
            transport=broken_transport,
            clock=lambda: NOW,
            sleeper=lambda delay: None,
            max_attempts=3,
        )
        with self.assertRaisesRegex(WeatherFeedError, "after 3 attempts"):
            adapter.fetch_kickoff_weather(
                STADIUM, datetime(2026, 12, 20, 15, tzinfo=timezone.utc)
            )
        self.assertEqual(len(calls), 3)


if __name__ == "__main__":
    unittest.main()
