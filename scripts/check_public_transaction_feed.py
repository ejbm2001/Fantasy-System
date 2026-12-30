"""Live, read-only smoke check for ESPN's public NFL transaction feed."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dna.transaction_feed import ESPNTransactionAdapter


def main() -> int:
    result = ESPNTransactionAdapter(timeout_seconds=30).fetch_transactions()
    if not result.complete or result.rejected:
        detail = result.rejected[0] if result.rejected else "provider-reported pages or row coverage are incomplete"
        raise SystemExit(
            "LIVE_SOURCE_ERROR source=espn-transactions "
            f"reported_count={result.reported_count} pages={result.pages_retrieved}/"
            f"{result.page_count} rejected={len(result.rejected)} reason={detail}"
        )
    print(
        "LIVE_SOURCE_OK "
        "source=espn-public-nfl-transactions "
        f"records={len(result.transactions)} "
        f"reported_count={result.reported_count} "
        f"pages={result.pages_retrieved}/{result.page_count} "
        f"duplicates={result.duplicates_ignored} "
        f"no_events={str(not result.transactions).lower()} "
        "event_classification=inferred evidence_status=inferred"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
