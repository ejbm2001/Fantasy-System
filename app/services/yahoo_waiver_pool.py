"""Build complete, identity-resolved Yahoo waiver-pool snapshots.

The adapter is the only code path allowed to create a verified Yahoo pool snapshot.
It verifies the authenticated league scope, follows pagination to an explicit terminal
page, resolves provider IDs through the canonical crosswalk, and fails closed on gaps.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import LeagueProfileRow
from app.services.player_identity import resolve_canonical_player_id
from app.services.waiver_availability import WaiverPoolSnapshot
from app.services.yahoo_api import fetch_yahoo_available_players

MAX_WAIVER_POOL_PAGES = 20
WAIVER_POOL_PAGE_SIZE = 25


def _walk(value: Any):
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from _walk(child)
    elif isinstance(value, list):
        for child in value:
            yield from _walk(child)


def _provider_player_ids(payload: dict[str, Any]) -> tuple[str, ...]:
    if not isinstance(payload, dict):
        raise ValueError("Yahoo available-player page must be an object")
    found: list[str] = []
    seen: set[str] = set()
    for node in _walk(payload):
        raw_id = node.get("player_id")
        if raw_id is None:
            key = node.get("player_key")
            if isinstance(key, str) and ".p." in key:
                raw_id = key.rsplit(".p.", 1)[1]
        if raw_id is None:
            continue
        player_id = str(raw_id).strip()
        if not player_id:
            raise ValueError("Yahoo waiver page contains a blank player ID")
        if player_id not in seen:
            found.append(player_id)
            seen.add(player_id)
    return tuple(found)


def build_yahoo_waiver_pool_snapshot(
    session: Session,
    *,
    owner_id: str,
    provider_user_id: str,
    league_id: str,
    season: int,
    league_key: str,
    access_token: str,
    now: datetime | None = None,
    page_size: int = WAIVER_POOL_PAGE_SIZE,
    max_pages: int = MAX_WAIVER_POOL_PAGES,
    fetch_page: Callable[..., dict[str, Any]] = fetch_yahoo_available_players,
) -> WaiverPoolSnapshot:
    """Fetch every free-agent page and return a verified canonical-ID snapshot."""
    checked_at = now or datetime.now(UTC)
    if checked_at.tzinfo is None or checked_at.utcoffset() is None:
        raise ValueError("snapshot time must include timezone information")
    if not 1 <= page_size <= WAIVER_POOL_PAGE_SIZE:
        raise ValueError("Yahoo waiver page size must be between 1 and 25")
    if not 1 <= max_pages <= MAX_WAIVER_POOL_PAGES:
        raise ValueError("Yahoo waiver page limit is outside the safe bound")
    parts = league_key.strip().split(".")
    if len(parts) != 3 or parts[1] != "l" or parts[2] != league_id.strip():
        raise ValueError("Yahoo league key does not match the requested league identity")

    profile = session.scalar(
        select(LeagueProfileRow).where(
            LeagueProfileRow.owner_id == owner_id.strip(),
            LeagueProfileRow.provider == "yahoo",
            LeagueProfileRow.provider_user_id == provider_user_id.strip(),
            LeagueProfileRow.provider_league_id == league_id.strip(),
            LeagueProfileRow.season == season,
        )
    )
    if profile is None or profile.verification_state != "verified":
        raise ValueError("verified Yahoo league profile is required for waiver-pool retrieval")
    if profile.provider_team_id is None or not profile.provider_team_id.strip():
        raise ValueError("verified Yahoo team identity is required for waiver-pool retrieval")

    provider_ids: list[str] = []
    seen_provider_ids: set[str] = set()
    complete = False
    for page_number in range(max_pages):
        start = page_number * page_size
        payload = fetch_page(
            access_token,
            league_key,
            start=start,
            count=page_size,
        )
        page_ids = _provider_player_ids(payload)
        if any(player_id in seen_provider_ids for player_id in page_ids):
            raise ValueError("Yahoo waiver pagination returned duplicate player identities")
        provider_ids.extend(page_ids)
        seen_provider_ids.update(page_ids)
        if len(page_ids) < page_size:
            complete = True
            break
    if not complete:
        raise ValueError("Yahoo waiver pool exceeded the safe page limit; snapshot is incomplete")
    if not provider_ids:
        raise ValueError("Yahoo returned an empty waiver pool; refusing to certify completeness")

    canonical_ids = []
    for provider_player_id in provider_ids:
        canonical_ids.append(
            resolve_canonical_player_id(
                session,
                provider="yahoo",
                provider_player_id=provider_player_id,
            )
        )
    if len(set(canonical_ids)) != len(canonical_ids):
        raise ValueError("Yahoo waiver pool maps multiple provider IDs to one canonical player")

    identity_payload = {
        "league_key": league_key,
        "season": season,
        "provider_player_ids": provider_ids,
        "canonical_player_ids": canonical_ids,
        "retrieved_at": checked_at.astimezone(UTC).isoformat(),
    }
    digest = hashlib.sha256(
        json.dumps(identity_payload, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    return WaiverPoolSnapshot(
        owner_id=owner_id.strip(),
        provider="yahoo",
        provider_user_id=provider_user_id.strip(),
        provider_league_id=league_id.strip(),
        season=season,
        source_provider="yahoo",
        source_record_id=f"yahoo-waiver-pool:{league_id}:{digest}",
        verification_state="verified",
        complete=True,
        retrieved_at=checked_at.astimezone(UTC),
        available_player_ids=tuple(canonical_ids),
    )
