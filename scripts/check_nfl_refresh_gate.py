"""Fail-closed gate for the scheduled NFL refresh workflow."""
import os
from pathlib import Path

from dna.feed_contract import load_feed_contract


def main() -> int:
    missing = []
    if not os.environ.get("SPORTSDATAIO_API_KEY"):
        missing.append("SPORTSDATAIO_API_KEY secret")
    if os.environ.get("SPORTSDATAIO_NFL_FEEDS_ENABLED", "").lower() != "true":
        missing.append("SPORTSDATAIO_NFL_FEEDS_ENABLED=true repository variable")
    if os.environ.get("SPORTSDATAIO_NFL_FEEDS_CONFIGURED", "").lower() != "true":
        missing.append("SPORTSDATAIO_NFL_FEEDS_CONFIGURED=true after licensed schema validation")
    if missing:
        print("NFL refresh safely skipped; missing gates: " + ", ".join(missing))
        return 0

    contract_path = Path(os.environ.get(
        "SPORTSDATAIO_NFL_FEEDS_CONFIG", "config/sportsdataio_nfl_feeds.json"
    ))
    try:
        feeds = load_feed_contract(contract_path)
    except ValueError as exc:
        # Validation errors contain field names only, never document values/secrets.
        print(f"NFL refresh safely blocked; feed contract invalid: {exc}")
        return 0

    print(
        f"NFL feed contract validated ({len(feeds)} feeds), but live polling remains "
        "blocked until a separate live-poll acceptance flag and runner review are approved."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
