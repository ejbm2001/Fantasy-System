"""Live, read-only ESPN NFL current market-line smoke check."""
from __future__ import annotations

import os
import sys
from pathlib import Path
from datetime import datetime, timezone

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dna.market_feed import ESPNMarketAdapter


def main() -> int:
    now = datetime.now(timezone.utc)
    week = int(os.environ.get("DNA_NFL_WEEK", "16"))
    result = ESPNMarketAdapter(timeout_seconds=20).fetch_week(now.year, week)
    handle_coverage = sum(item.handle_pct is not None for item in result.lines)
    ticket_coverage = sum(item.ticket_pct is not None for item in result.lines)
    print(
        "LIVE_SOURCE_OK " if result.complete else "LIVE_SOURCE_PARTIAL ",
        f"source=espn-public-market-lines season={result.season} week={result.week} "
        f"events={result.events_seen} lines={len(result.lines)} "
        f"events_without_odds={len(result.events_without_odds)} rejected={len(result.rejected)} "
        f"handle_percentage_records={handle_coverage} "
        f"ticket_percentage_records={ticket_coverage} evidence_status=inferred",
        sep="",
    )
    if not result.complete:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
