"""Resolve Yahoo roster payloads through exact provider IDs, never player names.

This parser is deliberately not an authenticity boundary. It preserves Yahoo-observed
eligibility as unverified until an OAuth-backed provider identity check is wired in.
"""

from typing import Any

from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from app.db.models import NFLPlayerRow
from app.services.player_identity import resolve_canonical_player_id


class YahooRosterPlayer(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    provider_player_id: str
    canonical_player_id: str
    full_name: str
    position: str
    eligible_positions: tuple[str, ...]
    eligibility_state: str
    selected_position: str | None = None
    lineup_slot_state: str = "unknown"
    lock_state: str = "unknown"


def _walk(value: Any):
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from _walk(child)
    elif isinstance(value, list):
        for child in value:
            yield from _walk(child)


def _name(player: dict[str, Any]) -> str | None:
    raw = player.get("name")
    if isinstance(raw, dict):
        raw = raw.get("full") or raw.get("first") or raw.get("last")
    if raw is None:
        raw = player.get("full_name")
    return str(raw).strip() if raw is not None and str(raw).strip() else None


def _eligible_positions(player: dict[str, Any]) -> tuple[str, ...]:
    raw = player.get("eligible_positions")
    if raw is None:
        raw = player.get("eligible_position")
    if isinstance(raw, dict):
        raw = raw.get("position", raw.get("eligible_position"))
    if raw is None:
        return ()
    values = raw if isinstance(raw, list) else [raw]
    positions = []
    for item in values:
        if isinstance(item, dict):
            item = item.get("position") or item.get("eligible_position")
        if item is not None and str(item).strip():
            positions.append(str(item).strip().upper())
    return tuple(dict.fromkeys(positions))


def _selected_position(player: dict[str, Any]) -> str | None:
    raw = player.get("selected_position")
    if isinstance(raw, list):
        values = [item for item in raw if isinstance(item, dict)]
        raw = values[0] if len(values) == 1 else None
    if isinstance(raw, dict):
        raw = raw.get("position")
    if raw is None:
        return None
    value = str(raw).strip().upper()
    return value or None


def parse_yahoo_roster_players(
    session: Session, payload: dict[str, Any]
) -> list[YahooRosterPlayer]:
    """Parse roster members and resolve each Yahoo ID through the canonical crosswalk.

    Names are display-only and are never used for identity resolution. Unknown IDs,
    missing canonical players, duplicate provider IDs, duplicate canonical identities,
    and position conflicts fail closed. Eligibility is labelled
    provider_observed_unverified because this parser alone cannot prove the payload
    came from the authenticated Yahoo account.
    """
    if not isinstance(payload, dict):
        raise ValueError("Yahoo roster payload must be an object")

    players = []
    seen_provider_ids: set[str] = set()
    seen_canonical_ids: set[str] = set()
    for node in _walk(payload):
        raw_id = node.get("player_id")
        if raw_id is None:
            player_key = node.get("player_key")
            if isinstance(player_key, str) and ".p." in player_key:
                raw_id = player_key.rsplit(".p.", 1)[1]
        name = _name(node)
        if raw_id is None or name is None:
            continue
        provider_id = str(raw_id).strip()
        if not provider_id:
            raise ValueError("Yahoo roster contains a blank provider player ID")
        if provider_id in seen_provider_ids:
            raise ValueError("Yahoo roster contains duplicate provider player identities")
        seen_provider_ids.add(provider_id)

        canonical_id = resolve_canonical_player_id(
            session, provider="yahoo", provider_player_id=provider_id
        )
        if canonical_id in seen_canonical_ids:
            raise ValueError("Yahoo roster contains duplicate canonical player identities")
        seen_canonical_ids.add(canonical_id)

        canonical = session.get(NFLPlayerRow, canonical_id)
        if canonical is None:
            raise LookupError("Yahoo roster mapping references a missing canonical player")

        raw_position = node.get("display_position") or node.get("primary_position")
        if raw_position is not None:
            position = str(raw_position).strip().upper()
        else:
            position = canonical.position
        if position != canonical.position.upper():
            raise ValueError("Yahoo roster position conflicts with canonical player position")

        eligible = _eligible_positions(node)
        selected_position = _selected_position(node)
        lineup_slot_state = (
            "bench" if selected_position == "BN"
            else "injured_reserve" if selected_position == "IR"
            else "assigned_non_bench_slot" if selected_position is not None
            else "unknown"
        )
        players.append(
            YahooRosterPlayer(
                provider_player_id=provider_id,
                canonical_player_id=canonical_id,
                full_name=canonical.full_name,
                position=canonical.position.upper(),
                eligible_positions=eligible,
                eligibility_state="provider_observed_unverified" if eligible else "unknown",
                selected_position=selected_position,
                lineup_slot_state=lineup_slot_state,
                lock_state="unknown",
            )
        )

    if not players:
        raise ValueError("Yahoo roster payload contains no recognizable player records")
    return players
