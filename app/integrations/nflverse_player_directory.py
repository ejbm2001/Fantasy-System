"""Authoritative nflverse player-directory ingestion.

Canonical identity is the exact GSIS identifier. Names are display metadata only;
they are never used to join provider identities. Optional provider IDs are mapped
only when supplied in the same authoritative directory record.
"""
from __future__ import annotations

import csv
import io
from datetime import UTC, datetime
from typing import Any, Iterable

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import NFLPlayerRow, PlayerCrosswalkRow
from app.services.player_identity import register_player_crosswalk

NFLVERSE_PLAYERS_URL = (
    "https://github.com/nflverse/nflverse-data/releases/download/players/players.csv"
)
_REQUIRED_COLUMNS = {"gsis_id", "display_name", "position"}
_OPTIONAL_PROVIDER_IDS = {
    "yahoo": "yahoo_id",
    "espn": "espn_id",
    "sleeper": "sleeper_id",
}


class PlayerDirectoryError(RuntimeError):
    """The authoritative player directory is unavailable or unsafe to import."""


def parse_nflverse_player_directory(
    csv_text: str, *, retrieved_at: datetime | None = None
) -> list[dict[str, str]]:
    """Parse directory rows, requiring GSIS IDs and rejecting duplicate identities."""
    timestamp = retrieved_at or datetime.now(UTC)
    if timestamp.tzinfo is None or timestamp.utcoffset() is None:
        raise ValueError("retrieved_at must include a timezone")
    try:
        reader = csv.DictReader(io.StringIO(csv_text))
        columns = set(reader.fieldnames or [])
        missing = _REQUIRED_COLUMNS - columns
        if missing:
            raise PlayerDirectoryError(
                "nflverse player directory missing required columns: "
                + ", ".join(sorted(missing))
            )
        records: list[dict[str, str]] = []
        seen: set[str] = set()
        for raw in reader:
            gsis_id = (raw.get("gsis_id") or "").strip()
            name = (raw.get("display_name") or "").strip()
            position = (raw.get("position") or "").strip().upper()
            if not gsis_id:
                continue
            if not name or not position:
                raise PlayerDirectoryError("directory row has an incomplete identified player")
            if gsis_id in seen:
                raise PlayerDirectoryError("directory contains duplicate GSIS player IDs")
            seen.add(gsis_id)
            record = {
                "gsis_id": gsis_id,
                "full_name": name,
                "position": position,
                "team": (raw.get("team") or "").strip().upper(),
                "status": (raw.get("status") or "").strip().lower(),
            }
            for provider, column in _OPTIONAL_PROVIDER_IDS.items():
                provider_id = (raw.get(column) or "").strip()
                if provider_id:
                    record[f"{provider}_id"] = provider_id
            records.append(record)
        return records
    except (csv.Error, UnicodeError) as exc:
        raise PlayerDirectoryError("nflverse player directory CSV is malformed") from exc


def fetch_nflverse_player_directory(
    *, client: Any | None = None, retrieved_at: datetime | None = None
) -> list[dict[str, str]]:
    """Fetch and parse the public directory; this operation performs no DB writes."""
    owns_client = client is None
    http = client or httpx.Client(follow_redirects=True, timeout=30.0)
    try:
        response = http.get(NFLVERSE_PLAYERS_URL, timeout=30.0)
        response.raise_for_status()
        return parse_nflverse_player_directory(
            response.text, retrieved_at=retrieved_at
        )
    except httpx.HTTPError as exc:
        raise PlayerDirectoryError("nflverse player directory request failed") from exc
    finally:
        if owns_client:
            http.close()


def import_nflverse_player_directory(
    session: Session,
    records: Iterable[dict[str, str]],
    *,
    retrieved_at: datetime,
) -> dict[str, int]:
    """Import exact GSIS identities and directory-supplied provider IDs atomically.

    Existing identity conflicts are rejected. Team/status metadata may refresh from
    this source, but canonical IDs and existing provider crosswalks are never remapped.
    """
    if retrieved_at.tzinfo is None or retrieved_at.utcoffset() is None:
        raise ValueError("retrieved_at must include a timezone")
    counts = {"players_created": 0, "players_updated": 0, "crosswalks_created": 0}
    seen: set[str] = set()
    with session.begin_nested():
        for record in records:
            gsis_id = str(record.get("gsis_id", "")).strip()
            name = str(record.get("full_name", "")).strip()
            position = str(record.get("position", "")).strip().upper()
            if not gsis_id or not name or not position:
                raise ValueError("directory record requires GSIS ID, name and position")
            if gsis_id in seen:
                raise ValueError("directory batch contains duplicate GSIS IDs")
            seen.add(gsis_id)
            canonical_id = f"gsis:{gsis_id}"
            player = session.get(NFLPlayerRow, canonical_id)
            if player is None:
                player = NFLPlayerRow(
                    canonical_player_id=canonical_id,
                    full_name=name,
                    position=position,
                    current_team=(record.get("team") or "").strip().upper() or None,
                    roster_status=(record.get("status") or "unknown").strip().lower(),
                    source_provider="nflverse_player_directory",
                    source_record_id=gsis_id,
                    retrieved_at=retrieved_at,
                )
                session.add(player)
                session.flush()
                counts["players_created"] += 1
            else:
                if player.position.upper() != position:
                    raise ValueError("GSIS identity conflicts with existing canonical position")
                if player.full_name.casefold() != name.casefold():
                    raise ValueError("GSIS identity conflicts with existing canonical name")
                player.current_team = (record.get("team") or "").strip().upper() or None
                player.roster_status = (record.get("status") or "unknown").strip().lower()
                player.source_provider = "nflverse_player_directory"
                player.source_record_id = gsis_id
                player.retrieved_at = retrieved_at
                counts["players_updated"] += 1

            for provider, field in (("nflverse", "gsis_id"), *_OPTIONAL_PROVIDER_IDS.items()):
                provider_id = str(record.get(field) or "").strip()
                if not provider_id:
                    continue
                existing = session.scalar(
                    select(PlayerCrosswalkRow).where(
                        PlayerCrosswalkRow.provider == provider,
                        PlayerCrosswalkRow.provider_player_id == provider_id,
                    )
                )
                if existing is not None:
                    if existing.canonical_player_id != canonical_id:
                        raise ValueError(
                            f"{provider} player ID is already mapped to another canonical player"
                        )
                    continue
                register_player_crosswalk(
                    session,
                    provider=provider,
                    provider_player_id=provider_id,
                    canonical_player_id=canonical_id,
                )
                counts["crosswalks_created"] += 1
    return counts
