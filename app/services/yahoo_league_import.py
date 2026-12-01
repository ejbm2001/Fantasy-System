"""Persist an authenticated Yahoo league snapshot into the correct tenant boundary."""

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
    """Normalize a response from the authenticated Yahoo API client and persist it.

    This function must only be called after the API request used a token retrieved
    from the same authenticated D.N.A. owner's token-vault record. The function
    preserves unknown field states instead of filling gaps from historical memory.
    """
    if not owner_id.strip() or not provider_user_id.strip():
        raise ValueError("Authenticated D.N.A. owner and Yahoo user identity are required")
    snapshot = parse_yahoo_league(
        payload,
        retrieved_at=retrieved_at,
        source_authenticated=True,
    )
    required_fields = {"roster_positions", "scoring_type", "scoring_categories"}
    required_present = required_fields.issubset(snapshot.observed_fields)
    all_fields_verified = all(state == "verified" for state in snapshot.field_states.values())
    verification_state = (
        "verified" if required_present and all_fields_verified else "partial"
    )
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
