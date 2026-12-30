"""Protected SportsDataIO polling entrypoint.

Live calls require all operational gates, including a separate explicit
SPORTSDATAIO_LIVE_POLL_ACCEPTED=true acknowledgement. This script must run in
an environment with durable storage; ephemeral CI runners are not production
storage.
"""
from __future__ import annotations

import os
from datetime import datetime, timezone
from pathlib import Path
from time import sleep

from dna.alert_store import SQLiteAlertStore
from dna.feed_contract import load_feed_contract
from dna.http_adapter import JsonRestNFLAdapter, _https_get
from dna.polling import NFLPollingRunner, SQLitePollingStateStore
from dna.reliability import RetryPolicy, SQLiteSourceHealthRegistry, retrying_transport


def main() -> int:
    required = {
        "SPORTSDATAIO_API_KEY": bool(os.environ.get("SPORTSDATAIO_API_KEY")),
        "SPORTSDATAIO_NFL_FEEDS_ENABLED=true": os.environ.get("SPORTSDATAIO_NFL_FEEDS_ENABLED", "").lower() == "true",
        "SPORTSDATAIO_NFL_FEEDS_CONFIGURED=true": os.environ.get("SPORTSDATAIO_NFL_FEEDS_CONFIGURED", "").lower() == "true",
        "SPORTSDATAIO_LIVE_POLL_ACCEPTED=true": os.environ.get("SPORTSDATAIO_LIVE_POLL_ACCEPTED", "").lower() == "true",
    }
    missing = [name for name, passed in required.items() if not passed]
    if missing:
        print("NFL live polling safely blocked; missing gates: " + ", ".join(missing))
        return 0

    try:
        contracts = load_feed_contract(os.environ.get(
            "SPORTSDATAIO_NFL_FEEDS_CONFIG", "config/sportsdataio_nfl_feeds.json"
        ))
    except ValueError as exc:
        print(f"NFL live polling safely blocked; invalid feed contract: {exc}")
        return 0

    database_path = os.environ.get("DNA_NFL_REFRESH_DB")
    if not database_path:
        print("NFL live polling safely blocked; DNA_NFL_REFRESH_DB must point to durable storage.")
        return 0
    db_parent = Path(database_path).expanduser().resolve().parent
    if not db_parent.exists() or not db_parent.is_dir():
        print("NFL live polling safely blocked; durable database directory does not exist.")
        return 0

    secret = os.environ["SPORTSDATAIO_API_KEY"]
    retrying = retrying_transport(_https_get, policy=RetryPolicy(), sleep=sleep)
    adapters = [
        JsonRestNFLAdapter(contract.config, secret=secret, transport=retrying)
        for contract in contracts
    ]
    state = SQLitePollingStateStore(database_path)
    health = SQLiteSourceHealthRegistry(database_path)
    alerts = SQLiteAlertStore(database_path)
    try:
        runner = NFLPollingRunner(
            state_store=state, health_registry=health, alert_store=alerts,
            clock=lambda: datetime.now(timezone.utc),
        )
        cycle = runner.run(adapters)
        print(
            f"NFL refresh completed: attempted={len(cycle.refresh.attempted_sources)}, "
            f"succeeded={len(cycle.refresh.successful_sources)}, "
            f"failed={len(cycle.refresh.failed_sources)}, alerts={len(cycle.alerts)}."
        )
        return 1 if cycle.refresh.wholly_failed else 0
    finally:
        state.close()
        health.close()
        alerts.close()


if __name__ == "__main__":
    raise SystemExit(main())
