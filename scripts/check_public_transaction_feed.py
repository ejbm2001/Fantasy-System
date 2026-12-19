"""Live, read-only smoke check for ESPN's public NFL transaction feed."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dna.transaction_feed import ESPNTransactionAdapter


def main() -> int:
    result = ESPNTransactionAdapter(timeout_seconds=20).fetch_transactions()
    if not result.transactions:
        raise SystemExit("LIVE_SOURCE_ERROR source=espn-transactions reason=empty-or-unusable-feed")
    print(
        "LIVE_SOURCE_OK "
        f"source=espn-public-nfl-transactions "
        f"records={len(result.transactions)} "
        f"reported_count={result.reported_count} "
        f"complete={str(result.complete).lower()} "
        f"rejected={len(result.rejected)} "
        f"evidence_status=inferred"
    )
    # A partial page is a successful source connection, but not complete
    # transaction evidence and must remain a shadow-readiness blocker.
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
