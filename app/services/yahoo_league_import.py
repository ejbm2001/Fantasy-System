"""Persist a fixture/unverified Yahoo snapshot; never assert provider authenticity."""

from datetime import datetime

from sqlalchemy.orm import Session

from app.db.models import LeagueProfileRow
from app.db.repositories import store_league_profile
from app.services.yahoo_import import parse_yahoo_league


def import_yahoo_league_snapshot(
    session: Session,
    *,
    owner_id: str,
    provider_user_id: str,
    payload: dict,
    retrieved_at: datetime,
    provider_team_id: str | None = None,
) -> LeagueProfileRow:
    """Normalize decoded Yahoo-shaped data and persist it as unverified.

    This helper does not prove an authenticated provider fetch. It deliberately
    preserves unknown field states and marks the profile partial until a future
    OAuth-backed importer enforces owner/token/provider identity binding.
    """
    if not owner_id.strip() or not provider_user_id.strip():
        raise ValueError("Authenticated D.N.A. owner and Yahoo user identity are required")
    # This helper has no authenticated Yahoo response or token-to-tenant proof.
    # It must never promote decoded input to verified.
    snapshot = parse_yahoo_league(payload, retrieved_at=retrieved_at)
    verification_state = "partial"
    configuration = {
        **snapshot.configuration,
        "_dna": {
            "configuration_version": snapshot.configuration_version,
            "field_states": snapshot.field_states,
            "observed_fields": snapshot.observed_fields,
        },
    }
    return store_league_profile(
        session,
        owner_id=owner_id,
        provider="yahoo",
        provider_user_id=provider_user_id,
        provider_league_id=snapshot.provider_league_id,
        provider_team_id=provider_team_id,
        season=snapshot.season,
        configuration=configuration,
        verification_state=verification_state,
        retrieved_at=snapshot.retrieved_at,
    )
