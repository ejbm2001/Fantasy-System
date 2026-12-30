"""Sync GSIS player records and the exact fantasy-platform ID bridge.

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
    fetch_ffverse_player_id_bridge_with_revision,
    fetch_nflverse_player_directory,
    import_ffverse_player_id_bridge,
    import_nflverse_player_directory,
)


def main() -> int:
    # Fetch complete sources before opening the database transaction.
    players = fetch_nflverse_player_directory()
    provider_ids, provider_ids_revision = fetch_ffverse_player_id_bridge_with_revision()
    factory = build_session_factory(get_settings().database_url)
    with factory() as session:
        with session.begin():
            player_counts = import_nflverse_player_directory(
                session, players, retrieved_at=datetime.now(UTC)
            )
            bridge_counts = import_ffverse_player_id_bridge(
                session, provider_ids, retrieved_at=datetime.now(UTC),
                source_revision=provider_ids_revision,
            )
    print(json.dumps({
        "status": "completed",
        "sources": ["nflverse_player_directory", "dynastyprocess_ffverse_player_ids"],
        "player_records_received": len(players),
        "provider_id_records_received": len(provider_ids),
        "provider_id_source_revision": provider_ids_revision,
        "player_import": player_counts,
        "provider_identity_candidate_preview": bridge_counts,
        "identity_join_policy": "exact_gsis_candidates_only_explicit_approval_required",
        "name_based_matching": False,
        "automatic_crosswalk_promotion": False,
        "sportsdataio_playerid_inferred_from_fantasy_data_id": False,
    }, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
