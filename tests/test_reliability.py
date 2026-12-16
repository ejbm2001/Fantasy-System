"""Tests for bounded retries and NFL provider source-health tracking."""
import unittest
import tempfile
from pathlib import Path
from datetime import datetime, timedelta, timezone

from dna.http_adapter import ProviderRequestError
from dna.reliability import (
    HealthTrackedAdapter,
    RetryPolicy,
    SourceHealthRegistry,
    SQLiteSourceHealthRegistry,
    SourceHealthState,
    retrying_transport,
)


class ReliabilityTests(unittest.TestCase):
    def test_retries_transient_failures_with_exponential_backoff(self):
        calls = []
        delays = []
        def transport(url, headers, timeout):
            calls.append(url)
            if len(calls) < 3:
                raise ProviderRequestError("temporary", status_code=503, retryable=True)
            return b"ok"
        wrapped = retrying_transport(
            transport,
            policy=RetryPolicy(max_attempts=3, base_delay_seconds=1, max_delay_seconds=5),
            sleep=delays.append,
        )
        self.assertEqual(wrapped("https://feed", {}, 1), b"ok")
        self.assertEqual(len(calls), 3)
        self.assertEqual(delays, [1, 2])

    def test_respects_retry_after(self):
        delays = []
        attempts = []
        def transport(url, headers, timeout):
            attempts.append(1)
            if len(attempts) == 1:
                raise ProviderRequestError("limited", status_code=429, retry_after_seconds=4, retryable=True)
            return b"ok"
        wrapped = retrying_transport(
            transport, policy=RetryPolicy(max_attempts=2, max_delay_seconds=5),
            sleep=delays.append,
        )
        self.assertEqual(wrapped("https://feed", {}, 1), b"ok")
        self.assertEqual(delays, [4])

    def test_does_not_retry_auth_or_nontransient_errors(self):
        attempts = []
        def transport(url, headers, timeout):
            attempts.append(1)
            raise ProviderRequestError("unauthorized", status_code=401, retryable=False)
        wrapped = retrying_transport(transport, sleep=lambda _: None)
        with self.assertRaises(ProviderRequestError):
            wrapped("https://feed", {}, 1)
        self.assertEqual(len(attempts), 1)

    def test_does_not_retry_earlier_than_long_retry_after(self):
        attempts = []
        def transport(url, headers, timeout):
            attempts.append(1)
            raise ProviderRequestError("slow down", status_code=429, retry_after_seconds=60, retryable=True)
        wrapped = retrying_transport(
            transport, policy=RetryPolicy(max_attempts=3, max_delay_seconds=10),
            sleep=lambda _: self.fail("must not retry before Retry-After"),
        )
        with self.assertRaises(ProviderRequestError):
            wrapped("https://feed", {}, 1)
        self.assertEqual(len(attempts), 1)

    def test_rejects_invalid_retry_policy(self):
        with self.assertRaises(ValueError):
            RetryPolicy(max_attempts=0)

    def test_health_transitions_unknown_healthy_degraded_failed_and_recovered(self):
        registry = SourceHealthRegistry(failed_after=2)
        now = datetime(2026, 12, 15, 20, tzinfo=timezone.utc)
        self.assertEqual(registry.snapshot("sportsdataio", now=now).state, SourceHealthState.UNKNOWN)
        self.assertEqual(registry.record_success("sportsdataio", at=now).state, SourceHealthState.HEALTHY)
        err = ProviderRequestError("temporary", status_code=503, retryable=True)
        self.assertEqual(registry.record_failure("sportsdataio", at=now, error=err).state, SourceHealthState.DEGRADED)
        self.assertEqual(registry.record_failure("sportsdataio", at=now, error=err).state, SourceHealthState.FAILED)
        self.assertEqual(registry.record_success("sportsdataio", at=now + timedelta(minutes=1)).state, SourceHealthState.HEALTHY)

    def test_first_failed_poll_is_degraded_until_threshold(self):
        registry = SourceHealthRegistry(failed_after=2)
        now = datetime(2026, 12, 15, 20, tzinfo=timezone.utc)
        health = registry.record_failure(
            "sportsdataio", at=now,
            error=ProviderRequestError("unavailable", status_code=503, retryable=True),
        )
        self.assertEqual(health.state, SourceHealthState.DEGRADED)

    def test_health_marks_successful_but_old_feed_stale(self):
        registry = SourceHealthRegistry(stale_after=timedelta(minutes=30))
        now = datetime(2026, 12, 15, 20, tzinfo=timezone.utc)
        registry.record_success("sportsdataio", at=now)
        self.assertEqual(
            registry.snapshot("sportsdataio", now=now + timedelta(minutes=31)).state,
            SourceHealthState.STALE,
        )

    def test_health_never_persists_exception_message_or_secret(self):
        registry = SourceHealthRegistry()
        now = datetime(2026, 12, 15, 20, tzinfo=timezone.utc)
        health = registry.record_failure(
            "sportsdataio", at=now,
            error=ProviderRequestError("api-key=do-not-log", status_code=403),
        )
        self.assertNotIn("do-not-log", health.last_error)
        self.assertEqual(health.last_error, "ProviderRequestError:HTTP_403")

    def test_health_rejects_naive_timestamps(self):
        registry = SourceHealthRegistry()
        with self.assertRaises(ValueError):
            registry.record_success("sportsdataio", at=datetime(2026, 12, 15))

    def test_sqlite_health_registry_persists_state_across_reopen(self):
        now = datetime(2026, 12, 15, 20, tzinfo=timezone.utc)
        with tempfile.TemporaryDirectory() as folder:
            database = str(Path(folder) / "health.sqlite3")
            first = SQLiteSourceHealthRegistry(database, failed_after=2)
            first.record_success("sportsdataio", at=now)
            first.record_failure(
                "sportsdataio", at=now + timedelta(minutes=1),
                error=ProviderRequestError("temporary", status_code=503, retryable=True),
            )
            first.close()

            reopened = SQLiteSourceHealthRegistry(database, failed_after=2)
            health = reopened.snapshot("sportsdataio", now=now + timedelta(minutes=2))
            self.assertEqual(health.state, SourceHealthState.DEGRADED)
            self.assertEqual(health.consecutive_failures, 1)
            self.assertEqual(health.last_success_at, now)
            reopened.close()

    def test_sqlite_registry_stores_only_sanitized_error_labels(self):
        now = datetime(2026, 12, 15, 20, tzinfo=timezone.utc)
        with tempfile.TemporaryDirectory() as folder:
            database = str(Path(folder) / "health.sqlite3")
            registry = SQLiteSourceHealthRegistry(database)
            health = registry.record_failure(
                "sportsdataio", at=now,
                error=ProviderRequestError("secret=never-store", status_code=403),
            )
            self.assertEqual(health.last_error, "ProviderRequestError:HTTP_403")
            self.assertNotIn("never-store", health.last_error)
            registry.close()

    def test_health_tracked_adapter_records_success_and_failure(self):
        now = datetime(2026, 12, 15, 20, tzinfo=timezone.utc)
        registry = SourceHealthRegistry()
        class FakeAdapter:
            source_name = "sportsdataio"
            fail = False
            def fetch_updates(self, *, since=None):
                if self.fail:
                    raise ProviderRequestError("outage", status_code=503, retryable=True)
                return ("update",)
        adapter = FakeAdapter()
        tracked = HealthTrackedAdapter(adapter, registry, clock=lambda: now)
        self.assertEqual(tracked.fetch_updates(), ("update",))
        self.assertEqual(registry.snapshot("sportsdataio", now=now).state, SourceHealthState.HEALTHY)
        adapter.fail = True
        with self.assertRaises(ProviderRequestError):
            tracked.fetch_updates()
        self.assertEqual(registry.snapshot("sportsdataio", now=now).state, SourceHealthState.DEGRADED)


if __name__ == "__main__":
    unittest.main()
