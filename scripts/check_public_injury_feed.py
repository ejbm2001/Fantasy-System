"""Live public-source smoke check for the current nflverse injury release."""
from __future__ import annotations

import sys
from pathlib import Path
from datetime import datetime, timezone

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dna.nflverse_public import NflverseInjuryFeedConfig, NflverseInjuryReportAdapter


def main() -> int:
    season = datetime.now(timezone.utc).year
    updates = NflverseInjuryReportAdapter(NflverseInjuryFeedConfig(season)).fetch_updates()
    if not updates:
        raise RuntimeError(f"nflverse injury release returned no usable {season} records")
    latest = max(item.occurred_at for item in updates)
    print(
        f"LIVE_SOURCE_OK source=nflverse-injury-reports season={season} "
        f"records={len(updates)} latest_source_timestamp={latest.isoformat()} "
        f"evidence_status=inferred"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
