"""Persist and evaluate authenticated league-specific roster eligibility."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.db.models import LeagueProfileRow, LeagueRosterPlayerRow
from app.services.yahoo_roster import YahooRosterPlayer

ROSTER_ELIGIBILITY_MAX_AGE = timedelta(hours=6)
LEAGUE_PROFILE_MAX_AGE = timedelta(days=7)
SUPERFLEX_PLAYER_POSITIONS = {"QB", "RB", "WR", "TE", "W/R/T", "Q/W/R/T"}
_SLOT_ALIASES = {
    "FLEX": "W/R/T",
    "SUPERFLEX": "Q/W/R/T",
    "SUPER_FLEX": "Q/W/R/T",
    "DST": "DEF",
    "D/ST": "DEF",
}


def is_lineup_slot_configured(configuration: dict, lineup_slot: str) -> bool:
    """Check the requested slot exists in the verified league configuration."""
    raw_slots = configuration.get("roster_positions")
    if raw_slots is None:
        raw_slots = configuration.get("roster")
    configured = set()
    if isinstance(raw_slots, dict):
        for position, count in raw_slots.items():
            if isinstance(count, dict):
                count = count.get("count")
            try:
                active_count = int(count)
            except (TypeError, ValueError):
                continue
            if active_count > 0:
                configured.add(str(position).strip().upper())
    elif isinstance(raw_slots, list):
        for item in raw_slots:
            if not isinstance(item, dict) or item.get("position") is None:
                continue
            try:
                active_count = int(item.get("count"))
            except (TypeError, ValueError):
                continue
            if active_count > 0:
                configured.add(str(item["position"]).strip().upper())

    slot = lineup_slot.strip().upper()
    candidates = {slot, _SLOT_ALIASES.get(slot, slot)}
    if slot in {"FLEX", "W/R/T"}:
        candidates.update({"FLEX", "W/R/T"})
    elif slot in {"SUPERFLEX", "SUPER_FLEX", "Q/W/R/T"}:
        candidates.update({"SUPERFLEX", "SUPER_FLEX", "Q/W/R/T"})
    elif slot in {"DST", "D/ST", "DEF"}:
        candidates.update({"DST", "D/ST", "DEF"})
    return bool(configured.intersection(candidates))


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
    if profile.verification_state != "verified":
        raise ValueError("a verified Yahoo league profile is required before roster persistence")
    if not profile.provider_user_id or not profile.provider_league_id or not profile.provider_team_id:
        raise ValueError("verified Yahoo account, league and team identifiers are required")
    if retrieved_at.tzinfo is None or retrieved_at.utcoffset() is None:
        raise ValueError("roster retrieval timestamp must include a timezone")

    retrieved = retrieved_at.astimezone(UTC)
    if not players:
        raise ValueError("Yahoo roster snapshot cannot be empty")
    scope = (
        LeagueRosterPlayerRow.owner_id == owner_id,
        LeagueRosterPlayerRow.provider == "yahoo",
        LeagueRosterPlayerRow.provider_league_id == profile.provider_league_id,
        LeagueRosterPlayerRow.season == profile.season,
    )
    existing = session.scalars(select(LeagueRosterPlayerRow).where(*scope)).all()
    if any(row.provider_user_id != profile.provider_user_id for row in existing):
        raise ValueError("roster snapshot provider identity does not match league profile")

    # Replace the complete snapshot atomically so dropped players cannot remain eligible.
    session.execute(delete(LeagueRosterPlayerRow).where(*scope))
    persisted = []
    for player in players:
        row = LeagueRosterPlayerRow(
            owner_id=owner_id,
            provider="yahoo",
            provider_user_id=profile.provider_user_id,
            provider_league_id=profile.provider_league_id,
            season=profile.season,
            canonical_player_id=player.canonical_player_id,
            position=player.position.upper(),
            eligible_positions=list(player.eligible_positions),
            verification_state="verified" if player.eligible_positions else "unknown",
            source_provider="yahoo",
            source_record_id=player.provider_player_id,
            retrieved_at=retrieved,
        )
        session.add(row)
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

    profile = session.scalar(
        select(LeagueProfileRow).where(
            LeagueProfileRow.owner_id == owner_id.strip(),
            LeagueProfileRow.provider == provider.strip().lower(),
            LeagueProfileRow.provider_league_id == league_id.strip(),
            LeagueProfileRow.season == season,
        )
    )
    profile_reasons = []
    if profile is None:
        profile_reasons.append("verified league profile is missing")
    else:
        if profile.verification_state != "verified":
            profile_reasons.append("league profile is not verified")
        profile_retrieved = profile.retrieved_at
        if profile_retrieved.tzinfo is None or profile_retrieved.utcoffset() is None:
            profile_retrieved = profile_retrieved.replace(tzinfo=UTC)
        profile_age = checked_at - profile_retrieved.astimezone(UTC)
        if profile_age < timedelta(0) or profile_age > LEAGUE_PROFILE_MAX_AGE:
            profile_reasons.append("league profile is stale or future-dated")
        if not is_lineup_slot_configured(profile.configuration, slot):
            profile_reasons.append(f"lineup slot {slot} is not configured in league settings")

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
        reasons = list(profile_reasons)
        if row is None:
            reasons.append("player is not present in the authenticated league roster snapshot")
        else:
            if profile is not None and row.provider_user_id != profile.provider_user_id:
                reasons.append("roster provider account does not match verified league profile")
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
            if slot in {"SUPERFLEX", "SUPER_FLEX", "Q/W/R/T"}:
                is_eligible = bool(eligible.intersection(SUPERFLEX_PLAYER_POSITIONS))
            else:
                is_eligible = required_slot in eligible
            if not is_eligible:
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
