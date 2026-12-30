"""Live, read-only current NFL stadium registry smoke check."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dna.stadium_registry import NflStadiumRegistryAdapter


def main() -> int:
    result = NflStadiumRegistryAdapter(timeout_seconds=20).fetch_current_stadiums()
    retractable = sum(item.roof == "retractable" for item in result.records)
    closed = sum(item.roof == "closed" for item in result.records)
    open_air = sum(item.roof == "open" for item in result.records)
    print(
        ("LIVE_SOURCE_OK" if result.complete else "LIVE_SOURCE_PARTIAL") + " "
        f"source=greerrenfl-current-stadium-registry teams={len(result.records)} "
        f"expected={result.expected_team_count} complete={str(result.complete).lower()} "
        f"open={open_air} closed={closed} retractable={retractable} "
        f"rejected={len(result.rejected_rows)}"
    )
    return 0 if result.complete else 1


if __name__ == "__main__":
    raise SystemExit(main())
