"""Persist a fixture/unverified Yahoo snapshot; never assert provider authenticity."""

from datetime import datetime

from sqlalchemy.orm import Session

from app.db.models import LeagueProfileRow
from app.db.repositories import (
    store_authenticated_yahoo_league_profile,
    store_league_profile,
)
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



def import_authenticated_yahoo_league_snapshot(
    session: Session,
    *,
    owner_id: str,
    authenticated_owner_id: str,
    provider_user_id: str,
    authenticated_provider_user_id: str,
    league_ref: dict[str, str | None],
    provider_team_id: str | None,
    payload: dict,
    retrieved_at: datetime,
) -> LeagueProfileRow:
    """Promote only a complete settings snapshot tied to the authenticated Yahoo account."""
    if not provider_team_id:
        return import_yahoo_league_snapshot(
            session,
            owner_id=owner_id,
            provider_user_id=provider_user_id,
            payload=payload,
            retrieved_at=retrieved_at,
            provider_team_id=None,
        )

    league_key = league_ref.get("league_key")
    league_id = league_ref.get("league_id")
    ref_season = league_ref.get("season")
    if not isinstance(league_key, str) or not league_key.strip():
        raise ValueError("authenticated Yahoo league reference is missing its league key")
    parts = league_key.split(".")
    if (
        len(parts) != 3
        or parts[1] != "l"
        or not parts[2].isdigit()
        or parts[2] != str(league_id)
    ):
        raise ValueError("authenticated Yahoo league key and ID do not match")
    if ref_season is None:
        raise ValueError("authenticated Yahoo league reference is missing its season")

    snapshot = parse_yahoo_league(payload, retrieved_at=retrieved_at)
    if snapshot.provider_league_id != str(league_id):
        raise ValueError("Yahoo settings response belongs to a different league")
    if snapshot.season != int(ref_season):
        raise ValueError("Yahoo settings season does not match authenticated league reference")
    if snapshot.retrieved_at > datetime.now(snapshot.retrieved_at.tzinfo):
        raise ValueError("Yahoo league retrieval timestamp is in the future")

    configuration = dict(snapshot.configuration)
    roster = configuration.get("roster_positions")
    scoring = configuration.get("scoring_categories")
    required = (
        "roster_positions",
        "scoring_type",
        "scoring_categories",
        "num_teams",
        "playoff_start_week",
        "num_playoff_teams",
        "uses_playoff_reseeding",
    )
    if any(configuration.get(field) is None for field in required):
        return import_yahoo_league_snapshot(
            session,
            owner_id=owner_id,
            provider_user_id=provider_user_id,
            payload=payload,
            retrieved_at=retrieved_at,
            provider_team_id=provider_team_id,
        )
    if not isinstance(roster, list) or not roster or any(
        not item.get("position") or not isinstance(item.get("count"), int) or item["count"] <= 0
        for item in roster
    ):
        raise ValueError("Yahoo roster-position configuration is incomplete or invalid")
    if not isinstance(scoring, list) or not scoring:
        raise ValueError("Yahoo scoring-category configuration is incomplete")
    try:
        team_count = int(configuration["num_teams"])
        playoff_start = int(configuration["playoff_start_week"])
        playoff_teams = int(configuration["num_playoff_teams"])
    except (TypeError, ValueError) as exc:
        raise ValueError("Yahoo league or playoff configuration is invalid") from exc
    if team_count < 2 or not 2 <= playoff_teams <= team_count or playoff_start < 1:
        raise ValueError("Yahoo league or playoff configuration is outside valid bounds")
    if not str(configuration["scoring_type"]).strip():
        raise ValueError("Yahoo scoring type is missing")
    reseeding = configuration["uses_playoff_reseeding"]
    if isinstance(reseeding, str):
        normalized = reseeding.strip().lower()
        if normalized not in {"1", "0", "true", "false", "yes", "no"}:
            raise ValueError("Yahoo playoff reseeding value is invalid")
        reseeding = normalized in {"1", "true", "yes"}
    elif not isinstance(reseeding, bool):
        raise ValueError("Yahoo playoff reseeding value is invalid")
    configuration["uses_playoff_reseeding"] = reseeding
    configuration["_dna"] = {
        "configuration_version": snapshot.configuration_version,
        "field_states": {field: "verified" for field in required},
        "observed_fields": list(required),
        "verification_source": "authenticated_yahoo_oauth_import",
        "provider_user_id": authenticated_provider_user_id,
        "league_key": league_key,
        "team_key": f"{league_key}.t.{provider_team_id}",
        "retrieved_at": snapshot.retrieved_at.isoformat(),
    }
    return store_authenticated_yahoo_league_profile(
        session,
        owner_id=owner_id,
        authenticated_owner_id=authenticated_owner_id,
        provider_user_id=provider_user_id,
        authenticated_provider_user_id=authenticated_provider_user_id,
        provider_league_id=snapshot.provider_league_id,
        provider_team_id=provider_team_id,
        league_key=league_key,
        team_key=f"{league_key}.t.{provider_team_id}",
        season=snapshot.season,
        configuration=configuration,
        retrieved_at=snapshot.retrieved_at,
    )
