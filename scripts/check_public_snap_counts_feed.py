"""Live, read-only smoke check for nflverse weekly snap counts."""
from __future__ import annotations

import sys
from pathlib import Path
from datetime import datetime, timezone

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dna.snap_counts_feed import NflverseSnapCountsAdapter


def main() -> int:
    season = datetime.now(timezone.utc).year
    result = NflverseSnapCountsAdapter(season, timeout_seconds=30).fetch_records()
    if not result.records:
        raise SystemExit("LIVE_SOURCE_ERROR source=nflverse-snap-counts reason=empty-feed")
    weeks = sorted({item.week for item in result.records})
    print(
        "LIVE_SOURCE_OK "
        f"source=nflverse-pfr-snap-counts season={season} "
        f"records={len(result.records)} weeks={weeks} "
        f"rejected={len(result.rejected_rows)} "
        f"evidence_status=inferred timestamp_precision=week_plus_retrieval"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
