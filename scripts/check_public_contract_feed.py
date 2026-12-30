"""Live smoke check for the public nflverse historical contract Parquet feed."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dna.nflverse_contracts import NflverseContractsAdapter, normalize_contract_history


def main() -> int:
    records = NflverseContractsAdapter(timeout_seconds=60).fetch_records()
    if not records:
        raise SystemExit("LIVE_SOURCE_ERROR source=nflverse-contracts reason=empty-feed")
    active = sum(item.is_active for item in records)
    identified = sum(bool(item.player_id) for item in records)
    flagged = sum(bool(item.data_quality_flags) for item in records)
    history_entries = sum(len(item.contract_history) for item in records)
    normalized_events = normalize_contract_history(records)
    print(
        "LIVE_SOURCE_OK "
        f"source=nflverse-historical-contracts records={len(records)} "
        f"active_records={active} identified_records={identified} "
        f"records_with_quality_flags={flagged} nested_history_entries={history_entries} "
        f"normalized_history_events={len(normalized_events)} "
        "evidence_status=inferred date_precision=year_only format=parquet"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
