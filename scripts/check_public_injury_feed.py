"""Live public-source smoke check for the current nflverse injury release."""
from __future__ import annotations

import sys
from pathlib import Path
from datetime import datetime, timezone

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dna.nflverse_public import NflverseInjuryFeedConfig, NflverseInjuryReportAdapter


def main() -> int:
    season = datetime.now(timezone.utc).year
    snapshot = NflverseInjuryReportAdapter(
        NflverseInjuryFeedConfig(season)
    ).fetch_snapshot()
    if not snapshot.updates:
        raise RuntimeError(f"nflverse injury release returned no usable {season} records")
    print(
        ("LIVE_SOURCE_OK" if snapshot.complete else "LIVE_SOURCE_PARTIAL") + " "
        f"source=nflverse-injury-reports season={season} "
        f"records={len(snapshot.updates)} season_rows={snapshot.season_rows} "
        f"complete={str(snapshot.complete).lower()} rejected={len(snapshot.rejected_rows)} "
        f"retrieved_at={snapshot.retrieved_at.isoformat()} evidence_status=inferred"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
