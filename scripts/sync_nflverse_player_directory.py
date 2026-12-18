"""Operational, idempotent sync of the authoritative nflverse player directory.

Run against a staging database after migrations:
    python scripts/sync_nflverse_player_directory.py
"""
from __future__ import annotations

import json
import sys

from app.core.config import get_settings
from app.db.session import build_session_factory
from app.integrations.nflverse_player_directory import (
    fetch_nflverse_player_directory,
    import_nflverse_player_directory,
)


def main() -> int:
    settings = get_settings()
    records = fetch_nflverse_player_directory()
    factory = build_session_factory(settings.database_url)
    with factory() as session:
        with session.begin():
            counts = import_nflverse_player_directory(
                session, records, retrieved_at=__import__("datetime").datetime.now(
                    __import__("datetime").UTC
                )
            )
    print(json.dumps({
        "status": "completed",
        "source": "nflverse_player_directory",
        "records_received": len(records),
        **counts,
        "identity_join_policy": "exact_provider_ids_only",
        "name_based_matching": False,
    }, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
