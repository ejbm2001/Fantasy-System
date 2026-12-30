"""Fail-closed validation of a provider-observed league waiver pool.

Only server-side provider adapters should construct WaiverPoolSnapshot instances.
A caller-supplied list is not authoritative evidence of waiver availability.
"""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import LeagueProfileRow, LeagueRosterPlayerRow

WAIVER_POOL_MAX_AGE = timedelta(minutes=30)


@dataclass(frozen=True)
class WaiverPoolSnapshot:
    owner_id: str
    provider: str
    provider_user_id: str
    provider_league_id: str
    season: int
    source_provider: str
    source_record_id: str
    verification_state: str
    complete: bool
    retrieved_at: datetime
    available_player_ids: tuple[str, ...]


@dataclass(frozen=True)
class WaiverMoveEligibility:
    status: str
    reasons: tuple[str, ...]
    add_player_id: str
    drop_player_id: str
    pool_retrieved_at: datetime | None


def evaluate_waiver_move_eligibility(
    session: Session,
    *,
    owner_id: str,
    provider: str,
    league_id: str,
    season: int,
    add_player_id: str,
    drop_player_id: str,
    pool: WaiverPoolSnapshot | None,
    now: datetime | None = None,
) -> WaiverMoveEligibility:
    """Verify an add is in the complete provider pool and a drop is on this roster."""
    checked_at = now or datetime.now(UTC)
    if checked_at.tzinfo is None or checked_at.utcoffset() is None:
        raise ValueError("now must include a timezone")
    checked_at = checked_at.astimezone(UTC)

    normalized_owner = owner_id.strip()
    normalized_provider = provider.strip().lower()
    normalized_league = league_id.strip()
    add_id, drop_id = add_player_id.strip(), drop_player_id.strip()
    if not all((normalized_owner, normalized_provider, normalized_league, add_id, drop_id)):
        raise ValueError("owner, provider, league and both canonical player IDs are required")
    if add_id == drop_id:
        raise ValueError("add and drop player IDs must be distinct")

    profile = session.scalar(
        select(LeagueProfileRow).where(
            LeagueProfileRow.owner_id == normalized_owner,
            LeagueProfileRow.provider == normalized_provider,
            LeagueProfileRow.provider_league_id == normalized_league,
            LeagueProfileRow.season == season,
        )
    )
    reasons: list[str] = []
    if profile is None or profile.verification_state != "verified":
        reasons.append("verified league truth profile is missing")
    if pool is None:
        reasons.append("authoritative league-wide waiver pool is unavailable")
    else:
        if pool.owner_id != normalized_owner or pool.provider != normalized_provider:
            reasons.append("waiver pool tenant or provider scope mismatch")
        if (
            profile is None
            or pool.provider_user_id != profile.provider_user_id
            or pool.provider_league_id != normalized_league
            or pool.season != season
        ):
            reasons.append("waiver pool does not match the verified league identity")
        if pool.source_provider.strip().lower() != normalized_provider:
            reasons.append("waiver pool source provider is not authorized for this league")
        if not pool.source_record_id.strip():
            reasons.append("waiver pool source record ID is missing")
        if pool.verification_state != "verified":
            reasons.append("waiver pool snapshot is not verified")
        if not pool.complete:
            reasons.append("waiver pool snapshot is incomplete")
        retrieved = pool.retrieved_at
        if retrieved.tzinfo is None or retrieved.utcoffset() is None:
            reasons.append("waiver pool timestamp is missing timezone information")
        else:
            retrieved = retrieved.astimezone(UTC)
            age = checked_at - retrieved
            if age < timedelta(0) or age > WAIVER_POOL_MAX_AGE:
                reasons.append("waiver pool snapshot is stale or future-dated")
        ids = tuple(value.strip() for value in pool.available_player_ids)
        if not ids or any(not value for value in ids) or len(set(ids)) != len(ids):
            reasons.append("waiver pool player identities are empty, blank or duplicated")
        elif add_id not in ids:
            reasons.append("requested add is not listed in the verified league waiver pool")

    roster_rows = session.scalars(
        select(LeagueRosterPlayerRow).where(
            LeagueRosterPlayerRow.owner_id == normalized_owner,
            LeagueRosterPlayerRow.provider == normalized_provider,
            LeagueRosterPlayerRow.provider_league_id == normalized_league,
            LeagueRosterPlayerRow.season == season,
        )
    ).all()
    roster_by_id = {row.canonical_player_id: row for row in roster_rows}
    if add_id in roster_by_id:
        reasons.append("requested add is already on this team's roster")
    drop = roster_by_id.get(drop_id)
    if drop is None:
        reasons.append("requested drop is not on this team's verified roster snapshot")
    else:
        if drop.verification_state != "verified":
            reasons.append("requested drop roster membership is not verified")
        roster_time = drop.retrieved_at
        if roster_time.tzinfo is None or roster_time.utcoffset() is None:
            roster_time = roster_time.replace(tzinfo=UTC)
        roster_age = checked_at - roster_time.astimezone(UTC)
        if roster_age < timedelta(0) or roster_age > WAIVER_POOL_MAX_AGE:
            reasons.append("team roster snapshot is stale or future-dated")

    return WaiverMoveEligibility(
        status="block" if reasons else "allow",
        reasons=tuple(reasons),
        add_player_id=add_id,
        drop_player_id=drop_id,
        pool_retrieved_at=(
            pool.retrieved_at.astimezone(UTC)
            if pool is not None
            and pool.retrieved_at.tzinfo is not None
            and pool.retrieved_at.utcoffset() is not None
            else None
        ),
    )
