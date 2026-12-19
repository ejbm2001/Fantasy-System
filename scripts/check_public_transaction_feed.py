"""Live, read-only smoke check for ESPN's public NFL transaction feed."""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dna.transaction_feed import (
    ESPNTransactionAdapter, ESPN_TRANSACTIONS_URL, _https_get,
)


def main() -> int:
    result = ESPNTransactionAdapter(timeout_seconds=20).fetch_transactions()
    if not result.complete or result.rejected:
        detail = result.rejected[0] if result.rejected else "provider-reported page is incomplete"
        # Emit schema-only diagnostics (field names and JSON types), never player
        # names, descriptions, IDs, or raw provider records.
        try:
            document = json.loads(_https_get(ESPN_TRANSACTIONS_URL, 20))
            rows = document.get("transactions", [])
            first = rows[0] if rows else {}
            schema = {
                "top_level_keys": sorted(document) if isinstance(document, dict) else [],
                "page_index": document.get("pageIndex") if isinstance(document, dict) else None,
                "page_size": document.get("pageSize") if isinstance(document, dict) else None,
                "row_count": len(rows) if isinstance(rows, list) else None,
                "first_row_fields": {
                    key: (
                        {"type": type(value).__name__,
                         "nested_keys": sorted(value) if isinstance(value, dict) else None}
                    )
                    for key, value in first.items()
                } if isinstance(first, dict) else {},
            }
            print("TRANSACTION_SCHEMA_DIAGNOSTIC " + json.dumps(schema, sort_keys=True))
        except Exception as exc:
            print(f"TRANSACTION_SCHEMA_DIAGNOSTIC_FAILED error_type={type(exc).__name__}")
        raise SystemExit(
            "LIVE_SOURCE_ERROR source=espn-transactions "
            f"reported_count={result.reported_count} rejected={len(result.rejected)} "
            f"reason={detail}"
        )
    print(
        "LIVE_SOURCE_OK "
        "source=espn-public-nfl-transactions "
        f"records={len(result.transactions)} "
        f"reported_count={result.reported_count} "
        f"complete={str(result.complete).lower()} "
        f"no_events={str(not result.transactions).lower()} "
        f"rejected={len(result.rejected)} "
        "evidence_status=inferred"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
