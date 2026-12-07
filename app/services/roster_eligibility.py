"""Persist and evaluate authenticated league-specific roster eligibility."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import LeagueProfileRow, LeagueRosterPlayerRow
from app.services.yahoo_roster import YahooRosterPlayer

ROSTER_ELIGIBILITY_MAX_AGE = timedelta(hours=6)
_SLOT_ALIASES = {
    "FLEX": "W/R/T",
    "SUPERFLEX": "Q/W/R/T",
    "SUPER_FLEX": "Q/W/R/T",
    "DST": "DEF",
    "D/ST": "DEF",
}


def persist_authenticated_yahoo_roster(
    session: Session,
    *,
    owner_id: str,
    profile: LeagueProfileRow,
    players: list[YahooRosterPlayer],
    retrieved_at: datetime,
) -> list[LeagueRosterPlayerRow]:
    """Persist a roster only after the caller completed an OAuth-bound Yahoo fetch."""
    if profile.owner_id != owner_id or profile.provider != "yahoo":
        raise ValueError("roster snapshot does not match the authenticated league owner")
    if not profile.provider_user_id or not profile.provider_league_id:
        raise ValueError("verified Yahoo account and league identifiers are required")
    if retrieved_at.tzinfo is None or retrieved_at.utcoffset() is None:
        raise ValueError("roster retrieval timestamp must include a timezone")

    retrieved = retrieved_at.astimezone(UTC)
    persisted = []
    for player in players:
        row = session.scalar(
            select(LeagueRosterPlayerRow).where(
                LeagueRosterPlayerRow.owner_id == owner_id,
                LeagueRosterPlayerRow.provider == "yahoo",
                LeagueRosterPlayerRow.provider_league_id == profile.provider_league_id,
                LeagueRosterPlayerRow.season == profile.season,
                LeagueRosterPlayerRow.canonical_player_id == player.canonical_player_id,
            )
        )
        state = "verified" if player.eligible_positions else "unknown"
        values = {
            "provider_user_id": profile.provider_user_id,
            "position": player.position.upper(),
            "eligible_positions": list(player.eligible_positions),
            "verification_state": state,
            "source_provider": "yahoo",
            "source_record_id": player.provider_player_id,
            "retrieved_at": retrieved,
        }
        if row is None:
            row = LeagueRosterPlayerRow(
                owner_id=owner_id,
                provider="yahoo",
                provider_league_id=profile.provider_league_id,
                season=profile.season,
                canonical_player_id=player.canonical_player_id,
                **values,
            )
            session.add(row)
        else:
            if row.provider_user_id != profile.provider_user_id:
                raise ValueError("roster snapshot provider identity does not match league profile")
            for field, value in values.items():
                setattr(row, field, value)
        persisted.append(row)
    session.flush()
    return persisted


def evaluate_lineup_eligibility(
    session: Session,
    *,
    owner_id: str,
    provider: str,
    league_id: str,
    season: int,
    player_ids: list[str],
    lineup_slot: str,
    now: datetime | None = None,
) -> dict[str, dict]:
    """Verify both roster membership and exact league-slot eligibility server-side."""
    checked_at = now or datetime.now(UTC)
    if checked_at.tzinfo is None or checked_at.utcoffset() is None:
        raise ValueError("now must include a timezone")
    checked_at = checked_at.astimezone(UTC)
    normalized_ids = [value.strip() for value in player_ids]
    if not owner_id.strip() or not provider.strip() or not league_id.strip():
        raise ValueError("owner, provider and league identifiers are required")
    if not normalized_ids or any(not value for value in normalized_ids):
        raise ValueError("one or more valid canonical player IDs are required")
    if len(set(normalized_ids)) != len(normalized_ids):
        raise ValueError("player IDs must be unique")
    slot = lineup_slot.strip().upper()
    if not slot:
        raise ValueError("lineup slot is required")
    required_slot = _SLOT_ALIASES.get(slot, slot)

    rows = session.scalars(
        select(LeagueRosterPlayerRow).where(
            LeagueRosterPlayerRow.owner_id == owner_id.strip(),
            LeagueRosterPlayerRow.provider == provider.strip().lower(),
            LeagueRosterPlayerRow.provider_league_id == league_id.strip(),
            LeagueRosterPlayerRow.season == season,
            LeagueRosterPlayerRow.canonical_player_id.in_(normalized_ids),
        )
    ).all()
    by_player = {row.canonical_player_id: row for row in rows}
    results = {}
    for player_id in normalized_ids:
        row = by_player.get(player_id)
        reasons = []
        if row is None:
            reasons.append("player is not present in the authenticated league roster snapshot")
        else:
            if row.verification_state != "verified":
                reasons.append("roster eligibility is not verified")
            retrieved = row.retrieved_at
            if retrieved.tzinfo is None or retrieved.utcoffset() is None:
                # SQLite drops timezone metadata; snapshots are normalized to UTC on write.
                retrieved = retrieved.replace(tzinfo=UTC)
            age = checked_at - retrieved.astimezone(UTC)
            if age < timedelta(0) or age > ROSTER_ELIGIBILITY_MAX_AGE:
                reasons.append("roster eligibility snapshot is stale or future-dated")
            eligible = {str(value).strip().upper() for value in row.eligible_positions}
            if required_slot not in eligible:
                reasons.append(f"player is not eligible for lineup slot {slot}")
        results[player_id] = {
            "status": "block" if reasons else "allow",
            "reasons": reasons,
            "lineup_slot": slot,
            "required_provider_slot": required_slot,
            "verified_position": row.position if row else None,
            "eligible_positions": list(row.eligible_positions) if row else [],
            "retrieved_at": retrieved.isoformat() if row else None,
        }
    return results
