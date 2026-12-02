"""Strict provider-to-canonical NFL player identity resolution.

Mappings are explicit and append-only through this service. Unknown or conflicting
provider IDs fail closed; names are never used as an identity fallback.
"""

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.models import NFLPlayerRow, PlayerCrosswalkRow


def resolve_canonical_player_id(
    session: Session, *, provider: str, provider_player_id: str
) -> str:
    """Resolve only an exact provider ID mapping to an existing canonical player."""
    normalized_provider = provider.strip().lower()
    normalized_id = provider_player_id.strip()
    if not normalized_provider or not normalized_id:
        raise ValueError("provider and provider player ID are required")
    mapping = session.scalar(
        select(PlayerCrosswalkRow).where(
            PlayerCrosswalkRow.provider == normalized_provider,
            PlayerCrosswalkRow.provider_player_id == normalized_id,
        )
    )
    if mapping is None:
        raise LookupError("provider player ID has no canonical crosswalk mapping")
    player = session.get(NFLPlayerRow, mapping.canonical_player_id)
    if player is None:
        raise LookupError("crosswalk points to an unknown canonical NFL player")
    return mapping.canonical_player_id


def register_player_crosswalk(
    session: Session,
    *,
    provider: str,
    provider_player_id: str,
    canonical_player_id: str,
) -> PlayerCrosswalkRow:
    """Register an explicit mapping; exact retries are safe, remapping is rejected."""
    normalized_provider = provider.strip().lower()
    normalized_id = provider_player_id.strip()
    canonical_id = canonical_player_id.strip()
    if not normalized_provider or not normalized_id or not canonical_id:
        raise ValueError("provider and both player identifiers are required")
    if session.get(NFLPlayerRow, canonical_id) is None:
        raise LookupError("canonical player does not exist")
    existing = session.scalar(
        select(PlayerCrosswalkRow).where(
            PlayerCrosswalkRow.provider == normalized_provider,
            PlayerCrosswalkRow.provider_player_id == normalized_id,
        )
    )
    if existing is not None:
        if existing.canonical_player_id != canonical_id:
            raise ValueError("provider player ID is already mapped to another canonical player")
        return existing
    row = PlayerCrosswalkRow(
        provider=normalized_provider,
        provider_player_id=normalized_id,
        canonical_player_id=canonical_id,
    )
    try:
        with session.begin_nested():
            session.add(row)
            session.flush()
    except IntegrityError:
        winner = session.scalar(
            select(PlayerCrosswalkRow).where(
                PlayerCrosswalkRow.provider == normalized_provider,
                PlayerCrosswalkRow.provider_player_id == normalized_id,
            )
        )
        if winner is None:
            raise
        if winner.canonical_player_id != canonical_id:
            raise ValueError(
                "provider player ID is already mapped to another canonical player"
            )
        return winner
    return row
