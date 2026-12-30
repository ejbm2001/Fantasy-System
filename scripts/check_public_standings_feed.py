"""Live, read-only ESPN NFL standings smoke check."""
from datetime import datetime, timezone
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dna.team_standings_feed import ESPNStandingsAdapter


def main() -> int:
    season = datetime.now(timezone.utc).year
    result = ESPNStandingsAdapter(timeout_seconds=20).fetch_standings(season)
    print(
        ("LIVE_SOURCE_OK" if result.complete else "LIVE_SOURCE_PARTIAL") + " "
        f"source=espn-public-nfl-standings season={season} "
        f"teams={len(result.teams)} expected={result.expected_team_count} "
        f"complete={str(result.complete).lower()} rejected={len(result.rejected_rows)} "
        f"teams_with_seed={sum(item.playoff_seed is not None for item in result.teams)} "
        f"explicit_clinch_markers={sum(item.clinched is True for item in result.teams)} "
        f"explicit_elimination_markers={sum(item.eliminated is True for item in result.teams)} "
        "evidence_status=inferred"
    )
    if result.rejected_rows:
        print("STANDINGS_REJECTIONS " + repr(result.rejected_rows[:10]))
    return 0 if result.complete else 1


if __name__ == "__main__":
    raise SystemExit(main())
