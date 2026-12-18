"""Sync authoritative GSIS player records and the fantasy ID crosswalk bridge.

Run against a staging database after migrations:
    python scripts/sync_nflverse_player_directory.py
"""
from __future__ import annotations

import json
import sys
from datetime import UTC, datetime

from app.core.config import get_settings
from app.db.session import build_session_factory
from app.integrations.nflverse_player_directory import (
    fetch_ffverse_player_id_bridge,
    fetch_nflverse_player_directory,
    import_ffverse_player_id_bridge,
    import_nflverse_player_directory,
)


def main() -> int:
    # Fetch both complete feeds before opening the DB transaction.
    players = fetch_nflverse_player_directory()
    provider_ids = fetch_ffverse_player_id_bridge()
    factory = build_session_factory(get_settings().database_url)
    with factory() as session:
        with session.begin():
            timestamp = datetime.now(UTC)
            player_counts = import_nflverse_player_directory(
                session, players, retrieved_at=timestamp
            )
            bridge_counts = import_ffverse_player_id_bridge(session, provider_ids)
    report = {
        "status": "completed",
        "sources": ["nflverse_player_directory", "dynastyprocess_ffverse_player_ids"],
        "player_records_received": len(players),
        "provider_id_records_received": len(provider_ids),
        "player_import": player_counts,
        "provider_crosswalk_import": bridge_counts,
        "identity_join_policy": "exact_gsis_and_provider_ids_only",
        "name_based_matching": False,
        "sportsdataio_playerid_inferred_from_fantasy_data_id": False,
    }
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
