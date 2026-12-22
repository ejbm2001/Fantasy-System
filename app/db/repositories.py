"""Small, explicit repository operations for source registration."""
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.db.models import LeagueProfileRow, SourceRegistryRow


def register_source(session: Session, *, provider_key: str, display_name: str,
                    source_type: str, supported_categories: list[str], enabled: bool = False):
    existing = session.scalar(select(SourceRegistryRow).where(
        SourceRegistryRow.provider_key == provider_key
    ))
    if existing is not None:
        existing.display_name = display_name
        existing.source_type = source_type
        existing.supported_categories = list(supported_categories)
        existing.enabled = enabled
        return existing
    row = SourceRegistryRow(provider_key=provider_key, display_name=display_name,
        source_type=source_type, supported_categories=list(supported_categories), enabled=enabled)
    session.add(row)
    return row


def get_league_profile(session: Session, *, owner_id: str, provider: str,
                       provider_league_id: str, season: int):
    """Fetch a league profile only within the authenticated owner's namespace."""
    if not owner_id or not provider or not provider_league_id:
        raise ValueError("owner, provider, and league identifiers are required")
    return session.scalar(select(LeagueProfileRow).where(
        LeagueProfileRow.owner_id == owner_id,
        LeagueProfileRow.provider == provider,
        LeagueProfileRow.provider_league_id == provider_league_id,
        LeagueProfileRow.season == season,
    ))
