"""Authoritative NFL identity catalogs using exact provider IDs only.

The nflverse player directory supplies GSIS canonical identities. DynastyProcess'
ffverse ID bridge supplies fantasy-platform and SportRadar identifiers keyed by
GSIS. Names are metadata and are never used to join identities.
"""

from __future__ import annotations

import csv
import io
from collections.abc import Iterable
from datetime import UTC, datetime
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import NFLPlayerRow, PlayerCrosswalkRow
from app.services.player_identity import register_player_crosswalk

NFLVERSE_PLAYERS_URL = (
    "https://github.com/nflverse/nflverse-data/releases/download/players/players.csv"
)
FFVERSE_PLAYER_IDS_URL = (
    "https://raw.githubusercontent.com/dynastyprocess/data/master/files/db_playerids.csv"
)
_REQUIRED_PLAYER_COLUMNS = {"gsis_id", "display_name", "position"}
_FFVERSE_PROVIDER_COLUMNS = {
    "sportradar": "sportradar_id",
    "yahoo": "yahoo_id",
    "espn": "espn_id",
    "sleeper": "sleeper_id",
    "fantasy_data": "fantasy_data_id",
    "pff": "pff_id",
    "pfr": "pfr_id",
    "mfl": "mfl_id",
}


class PlayerDirectoryError(RuntimeError):
    """An authoritative player identity feed is unavailable or unsafe to import."""


def _is_missing(value: Any) -> bool:
    return value is None or str(value).strip().upper() in {"", "NA", "N/A", "NULL"}


def _fetch_csv(url: str, *, client: Any | None = None) -> str:
    owns_client = client is None
    http = client or httpx.Client(follow_redirects=True, timeout=30.0)
    try:
        response = http.get(url, timeout=30.0)
        response.raise_for_status()
        return response.text
    except httpx.HTTPError as exc:
        raise PlayerDirectoryError("authoritative player identity feed request failed") from exc
    finally:
        if owns_client:
            http.close()


def parse_nflverse_player_directory(
    csv_text: str, *, retrieved_at: datetime | None = None
) -> list[dict[str, str]]:
    """Parse GSIS-keyed player metadata; ignore records without a GSIS identity."""
    timestamp = retrieved_at or datetime.now(UTC)
    if timestamp.tzinfo is None or timestamp.utcoffset() is None:
        raise ValueError("retrieved_at must include a timezone")
    try:
        reader = csv.DictReader(io.StringIO(csv_text))
        missing = _REQUIRED_PLAYER_COLUMNS - set(reader.fieldnames or [])
        if missing:
            raise PlayerDirectoryError(
                "nflverse player directory missing required columns: " + ", ".join(sorted(missing))
            )
        records: list[dict[str, str]] = []
        seen: set[str] = set()
        for raw in reader:
            gsis_id = (raw.get("gsis_id") or "").strip()
            if _is_missing(gsis_id):
                continue
            if gsis_id in seen:
                raise PlayerDirectoryError("nflverse directory contains duplicate GSIS IDs")
            seen.add(gsis_id)
            name = (raw.get("display_name") or "").strip()
            if not name:
                name = " ".join(
                    part
                    for part in (
                        (raw.get("first_name") or "").strip(),
                        (raw.get("last_name") or "").strip(),
                    )
                    if part
                )
            position = (raw.get("position") or "").strip().upper()
            # The upstream historical directory includes GSIS-linked rows for
            # non-player/placeholder records with no usable position. Preserve
            # strict player identity requirements without failing the full sync.
            if _is_missing(name) or _is_missing(position):
                continue
            records.append(
                {
                    "gsis_id": gsis_id,
                    "full_name": name,
                    "position": position,
                    "team": (raw.get("latest_team") or raw.get("team") or "").strip().upper(),
                    "status": (raw.get("status") or "unknown").strip().lower(),
                }
            )
        return records
    except (csv.Error, UnicodeError) as exc:
        raise PlayerDirectoryError("nflverse player directory CSV is malformed") from exc


def parse_ffverse_player_id_bridge(csv_text: str) -> list[dict[str, str]]:
    """Parse fantasy IDs keyed by GSIS; duplicate GSIS rows are allowed aliases."""
    try:
        reader = csv.DictReader(io.StringIO(csv_text))
        required = {"gsis_id", *_FFVERSE_PROVIDER_COLUMNS.values()}
        missing = required - set(reader.fieldnames or [])
        if missing:
            raise PlayerDirectoryError(
                "ffverse player ID bridge missing columns: " + ", ".join(sorted(missing))
            )
        records = []
        for raw in reader:
            gsis_id = (raw.get("gsis_id") or "").strip()
            if _is_missing(gsis_id):
                continue
            record = {"gsis_id": gsis_id}
            for provider, column in _FFVERSE_PROVIDER_COLUMNS.items():
                value = (raw.get(column) or "").strip()
                if not _is_missing(value):
                    record[f"{provider}_id"] = value
            records.append(record)
        return records
    except (csv.Error, UnicodeError) as exc:
        raise PlayerDirectoryError("ffverse player ID bridge CSV is malformed") from exc


def fetch_nflverse_player_directory(*, client: Any | None = None) -> list[dict[str, str]]:
    return parse_nflverse_player_directory(_fetch_csv(NFLVERSE_PLAYERS_URL, client=client))


def fetch_ffverse_player_id_bridge(*, client: Any | None = None) -> list[dict[str, str]]:
    return parse_ffverse_player_id_bridge(_fetch_csv(FFVERSE_PLAYER_IDS_URL, client=client))


def import_nflverse_player_directory(
    session: Session,
    records: Iterable[dict[str, str]],
    *,
    retrieved_at: datetime,
) -> dict[str, int]:
    """Import exact GSIS canonical identities; reject all conflicting metadata."""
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

            existing = session.scalar(
                select(PlayerCrosswalkRow).where(
                    PlayerCrosswalkRow.provider == "nflverse",
                    PlayerCrosswalkRow.provider_player_id == gsis_id,
                )
            )
            if existing is None:
                register_player_crosswalk(
                    session,
                    provider="nflverse",
                    provider_player_id=gsis_id,
                    canonical_player_id=canonical_id,
                )
                counts["crosswalks_created"] += 1
            elif existing.canonical_player_id != canonical_id:
                raise ValueError("nflverse GSIS ID is already mapped to another player")
    return counts


def import_ffverse_player_id_bridge(
    session: Session, records: Iterable[dict[str, str]]
) -> dict[str, int]:
    """Import unambiguous exact IDs; quarantine provider IDs reused across GSIS rows."""
    records = list(records)
    counts = {
        "crosswalks_created": 0,
        "unmatched_gsis_rows": 0,
        "provider_ids_seen": 0,
        "ambiguous_provider_ids_skipped": 0,
    }
    owners: dict[tuple[str, str], set[str]] = {}
    for record in records:
        gsis_id = str(record.get("gsis_id", "")).strip()
        canonical_id = f"gsis:{gsis_id}"
        if not gsis_id or session.get(NFLPlayerRow, canonical_id) is None:
            continue
        for provider in _FFVERSE_PROVIDER_COLUMNS:
            provider_id = str(record.get(f"{provider}_id") or "").strip()
            if provider_id:
                owners.setdefault((provider, provider_id), set()).add(canonical_id)
    ambiguous = {key for key, canonical_ids in owners.items() if len(canonical_ids) > 1}
    counts["ambiguous_provider_ids_skipped"] = len(ambiguous)

    seen_pairs: set[tuple[str, str, str]] = set()
    with session.begin_nested():
        for record in records:
            gsis_id = str(record.get("gsis_id", "")).strip()
            canonical_id = f"gsis:{gsis_id}"
            if not gsis_id or session.get(NFLPlayerRow, canonical_id) is None:
                counts["unmatched_gsis_rows"] += 1
                continue
            for provider in _FFVERSE_PROVIDER_COLUMNS:
                provider_id = str(record.get(f"{provider}_id") or "").strip()
                if not provider_id:
                    continue
                counts["provider_ids_seen"] += 1
                if (provider, provider_id) in ambiguous:
                    continue
                pair = (provider, provider_id, canonical_id)
                if pair in seen_pairs:
                    continue
                seen_pairs.add(pair)
                existing = session.scalar(
                    select(PlayerCrosswalkRow).where(
                        PlayerCrosswalkRow.provider == provider,
                        PlayerCrosswalkRow.provider_player_id == provider_id,
                    )
                )
                if existing is not None:
                    if existing.canonical_player_id != canonical_id:
                        raise ValueError(f"{provider} ID conflicts with an existing GSIS mapping")
                    continue
                register_player_crosswalk(
                    session,
                    provider=provider,
                    provider_player_id=provider_id,
                    canonical_player_id=canonical_id,
                )
                counts["crosswalks_created"] += 1
    return counts
