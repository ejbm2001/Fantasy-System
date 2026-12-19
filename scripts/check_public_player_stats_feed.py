"""Live, read-only nflverse weekly player usage feed smoke check."""
import sys
from pathlib import Path
from datetime import datetime, timezone

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dna.player_stats_feed import NflversePlayerStatsAdapter
from dna.player_usage import build_player_usage_trends


def main() -> int:
    season = datetime.now(timezone.utc).year
    result = NflversePlayerStatsAdapter(season, timeout_seconds=45).fetch_records()
    if not result.records:
        raise SystemExit("LIVE_SOURCE_ERROR source=nflverse-player-stats reason=empty-feed")
    trends = build_player_usage_trends(result.records)
    print(
        ("LIVE_SOURCE_OK" if result.complete else "LIVE_SOURCE_PARTIAL") + " "
        f"source=nflverse-weekly-player-stats season={season} "
        f"records={len(result.records)} trends={len(trends)} "
        f"unresolved_identities={result.unresolved_identity_count} "
        f"complete={str(result.complete).lower()} rejected={len(result.rejected_rows)} "
        f"retrieved_at={result.retrieved_at.isoformat()} evidence_status=inferred"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
