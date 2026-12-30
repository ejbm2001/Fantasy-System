"""Live, read-only smoke check for nflverse weekly snap counts."""
from __future__ import annotations

import sys
from collections import Counter
from pathlib import Path
from datetime import datetime, timezone

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dna.snap_counts_feed import NflverseSnapCountsAdapter


def main() -> int:
    season = datetime.now(timezone.utc).year
    result = NflverseSnapCountsAdapter(season, timeout_seconds=30).fetch_records()
    if not result.records:
        raise SystemExit("LIVE_SOURCE_ERROR source=nflverse-snap-counts reason=empty-feed")
    status = "LIVE_SOURCE_OK" if result.complete else "LIVE_SOURCE_PARTIAL"
    rejection_reasons = Counter(item.split(": ", 1)[-1] for item in result.rejected_rows)
    weeks = sorted({item.week for item in result.records})
    print(
        f"{status} "
        f"source=nflverse-pfr-snap-counts season={season} "
        f"records={len(result.records)} weeks={weeks} "
        f"complete={str(result.complete).lower()} "
        f"unresolved_identities={result.unresolved_identity_count} "
        f"rejected={len(result.rejected_rows)} rejection_reasons={dict(rejection_reasons)!r} "
        f"evidence_status=inferred timestamp_precision=week_plus_retrieval"
    )
    # Partial data is useful for diagnostics but must not satisfy the usage gate.
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
