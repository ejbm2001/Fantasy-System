import hashlib
import json
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.models import (
    ConflictRow,
    EvidenceRow,
    LeagueProfileRow,
    NFLPlayerRow,
    PlayerCrosswalkRow,
    SourceRegistryRow,
)
from app.services.integrity_firewall import EvidenceConflict, EvidenceRecord


def store_evidence(session: Session, record: EvidenceRecord) -> EvidenceRow:
    identity = (
        EvidenceRow.provider == record.provider,
        EvidenceRow.provider_record_id == record.provider_record_id,
        EvidenceRow.entity_type == record.entity_type,
        EvidenceRow.entity_id == record.entity_id,
        EvidenceRow.category == record.category.value,
    )

    def matches(existing: EvidenceRow) -> bool:
        return (
            existing.value == record.value
            and existing.state == record.state.value
            and existing.source_url == record.source_url
            and existing.payload_sha256 == record.payload_sha256
            and (
                None
                if existing.observed_at is None
                else (
                    existing.observed_at.replace(tzinfo=UTC)
                    if existing.observed_at.tzinfo is None
                    else existing.observed_at.astimezone(UTC)
                )
            )
            == record.observed_at
        )

    existing = session.scalar(select(EvidenceRow).where(*identity))
    if existing is not None:
        if not matches(existing):
            raise ValueError("provider evidence identity is already stored with different content")
        return existing

    row = EvidenceRow(
        entity_type=record.entity_type,
        entity_id=record.entity_id,
        category=record.category.value,
        value=record.value,
        provider=record.provider,
        provider_record_id=record.provider_record_id,
        state=record.state.value,
        retrieved_at=record.retrieved_at,
        observed_at=record.observed_at,
        source_url=record.source_url,
        payload_sha256=record.payload_sha256,
    )
    try:
        with session.begin_nested():
            session.add(row)
            session.flush()
    except IntegrityError:
        concurrent = session.scalar(select(EvidenceRow).where(*identity))
        if concurrent is None:
            raise
        if not matches(concurrent):
            raise ValueError("provider evidence identity is already stored with different content")
        return concurrent
    return row


def store_crosswalk(
    session: Session,
    *,
    provider: str,
    provider_player_id: str,
    canonical_player_id: str,
) -> PlayerCrosswalkRow:
    normalized_provider = provider.strip().lower()
    normalized_player_id = provider_player_id.strip()
    normalized_canonical_id = canonical_player_id.strip()
    if not normalized_provider or not normalized_player_id or not normalized_canonical_id:
        raise ValueError("provider and player IDs must not be blank")
    existing = session.scalar(
        select(PlayerCrosswalkRow).where(
            PlayerCrosswalkRow.provider == normalized_provider,
            PlayerCrosswalkRow.provider_player_id == normalized_player_id,
        )
    )
    if existing:
        if existing.canonical_player_id != normalized_canonical_id:
            raise ValueError("identity collision: provider ID already maps elsewhere")
        return existing
    row = PlayerCrosswalkRow(
        provider=normalized_provider,
        provider_player_id=normalized_player_id,
        canonical_player_id=normalized_canonical_id,
    )
    try:
        with session.begin_nested():
            session.add(row)
            session.flush()
    except IntegrityError:
        concurrent = session.scalar(
            select(PlayerCrosswalkRow).where(
                PlayerCrosswalkRow.provider == normalized_provider,
                PlayerCrosswalkRow.provider_player_id == normalized_player_id,
            )
        )
        if concurrent is None:
            raise
        if concurrent.canonical_player_id != normalized_canonical_id:
            raise ValueError("identity collision: provider ID already maps elsewhere")
        return concurrent
    return row


def store_conflict(session: Session, conflict: EvidenceConflict) -> ConflictRow:
    row = ConflictRow(
        entity_type=conflict.entity_type,
        entity_id=conflict.entity_id,
        category=conflict.category.value,
        values=conflict.values,
        providers=conflict.providers,
        detected_at=conflict.detected_at,
    )
    session.add(row)
    session.flush()
    return row


def register_source(
    session: Session,
    *,
    provider_key: str,
    display_name: str,
    source_type: str,
    supported_categories: list[str],
    authority_notes: str = "",
    enabled: bool = False,
) -> SourceRegistryRow:
    key = provider_key.strip().lower()
    if not key or not display_name.strip() or not source_type.strip():
        raise ValueError("source key, name and type are required")
    row = session.scalar(select(SourceRegistryRow).where(SourceRegistryRow.provider_key == key))
    if row is None:
        row = SourceRegistryRow(
            provider_key=key,
            display_name=display_name.strip(),
            source_type=source_type.strip(),
            supported_categories=sorted(set(supported_categories)),
            authority_notes=authority_notes,
            enabled=enabled,
        )
        session.add(row)
    else:
        row.display_name = display_name.strip()
        row.source_type = source_type.strip()
        row.supported_categories = sorted(set(supported_categories))
        row.authority_notes = authority_notes
        row.enabled = enabled
    session.flush()
    return row


def store_nfl_player(
    session: Session,
    *,
    canonical_player_id: str,
    full_name: str,
    position: str,
    current_team: str | None,
    roster_status: str,
    source_provider: str,
    source_record_id: str,
    retrieved_at: datetime,
) -> NFLPlayerRow:
    if retrieved_at.tzinfo is None or retrieved_at.utcoffset() is None:
        raise ValueError("player source timestamp must include a timezone")
    if not all(
        (
            canonical_player_id.strip(),
            full_name.strip(),
            position.strip(),
            source_provider.strip(),
            source_record_id.strip(),
        )
    ):
        raise ValueError("canonical ID, name, position and source provenance are required")
    row = session.get(NFLPlayerRow, canonical_player_id.strip())
    values = {
        "full_name": full_name.strip(),
        "position": position.strip().upper(),
        "current_team": current_team.strip().upper() if current_team else None,
        "roster_status": roster_status.strip().lower(),
        "source_provider": source_provider.strip().lower(),
        "source_record_id": source_record_id.strip(),
        "retrieved_at": retrieved_at.astimezone(UTC),
    }
    if row is None:
        row = NFLPlayerRow(canonical_player_id=canonical_player_id.strip(), **values)
        session.add(row)
    else:
        row_values = values
        if retrieved_at.astimezone(UTC) < row.retrieved_at:
            raise ValueError("stale player source cannot overwrite newer canonical data")
        for key, value in row_values.items():
            setattr(row, key, value)
    session.flush()
    return row


def _configuration_digest(configuration: dict) -> str:
    canonical = json.dumps(configuration, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _store_league_profile(
    session: Session,
    *,
    owner_id: str,
    provider: str,
    provider_user_id: str,
    provider_league_id: str,
    provider_team_id: str | None,
    season: int,
    configuration: dict,
    verification_state: str,
    retrieved_at: datetime,
) -> LeagueProfileRow:
    """Internal tenant-scoped league upsert; caller enforces verification authority."""
    if not all(
        value.strip() for value in (owner_id, provider, provider_user_id, provider_league_id)
    ):
        raise ValueError("owner, provider, provider user and league identifiers are required")
    if verification_state not in {"unknown", "partial", "imported_unverified", "verified"}:
        raise ValueError("unsupported league verification state")
    if retrieved_at.tzinfo is None or retrieved_at.utcoffset() is None:
        raise ValueError("league retrieval timestamp must include a timezone")
    normalized_provider = provider.strip().lower()
    row = session.scalar(
        select(LeagueProfileRow).where(
            LeagueProfileRow.owner_id == owner_id.strip(),
            LeagueProfileRow.provider == normalized_provider,
            LeagueProfileRow.provider_league_id == provider_league_id.strip(),
            LeagueProfileRow.season == season,
        )
    )
    if row is not None and row.provider_user_id != provider_user_id.strip():
        raise ValueError(
            "provider account identity mismatch: existing league belongs to another provider user"
        )
    values = {
        "provider_user_id": provider_user_id.strip(),
        "provider_team_id": provider_team_id.strip() if provider_team_id else None,
        "configuration": configuration,
        "configuration_hash": _configuration_digest(configuration),
        "verification_state": verification_state,
        "retrieved_at": retrieved_at.astimezone(UTC),
    }
    if row is None:
        row = LeagueProfileRow(
            owner_id=owner_id.strip(),
            provider=normalized_provider,
            provider_league_id=provider_league_id.strip(),
            season=season,
            **values,
        )
        session.add(row)
    else:
        for key, value in values.items():
            setattr(row, key, value)
    session.flush()
    return row


def store_league_profile(
    session: Session,
    *,
    owner_id: str,
    provider: str,
    provider_user_id: str,
    provider_league_id: str,
    provider_team_id: str | None,
    season: int,
    configuration: dict,
    verification_state: str,
    retrieved_at: datetime,
) -> LeagueProfileRow:
    """Persist unverified league data; callers cannot self-assert verification."""
    if verification_state == "verified":
        raise ValueError(
            "unsupported league verification state; authenticated provider verification "
            "is not implemented"
        )
    return _store_league_profile(
        session,
        owner_id=owner_id,
        provider=provider,
        provider_user_id=provider_user_id,
        provider_league_id=provider_league_id,
        provider_team_id=provider_team_id,
        season=season,
        configuration=configuration,
        verification_state=verification_state,
        retrieved_at=retrieved_at,
    )


def store_authenticated_yahoo_league_profile(
    session: Session,
    *,
    owner_id: str,
    authenticated_owner_id: str,
    provider_user_id: str,
    authenticated_provider_user_id: str,
    provider_league_id: str,
    provider_team_id: str,
    league_key: str,
    team_key: str,
    season: int,
    configuration: dict,
    retrieved_at: datetime,
) -> LeagueProfileRow:
    """Persist a verified Yahoo profile only with explicit OAuth-route identity evidence."""
    if owner_id != authenticated_owner_id:
        raise ValueError("authenticated owner does not match league owner")
    if provider_user_id != authenticated_provider_user_id:
        raise ValueError("authenticated Yahoo identity does not match league identity")
    if not provider_team_id or team_key != f"{league_key}.t.{provider_team_id}":
        raise ValueError("authenticated Yahoo team key does not match league/team identity")
    if league_key.rsplit(".", 1)[-1] != provider_league_id:
        raise ValueError("authenticated Yahoo league key does not match league identity")
    return _store_league_profile(
        session,
        owner_id=owner_id,
        provider="yahoo",
        provider_user_id=provider_user_id,
        provider_league_id=provider_league_id,
        provider_team_id=provider_team_id,
        season=season,
        configuration=configuration,
        verification_state="verified",
        retrieved_at=retrieved_at,
    )

def get_league_profile(
    session: Session, *, owner_id: str, provider: str, provider_league_id: str, season: int
) -> LeagueProfileRow | None:
    """Tenant-safe lookup: owner_id is mandatory and always part of the predicate."""
    return session.scalar(
        select(LeagueProfileRow).where(
            LeagueProfileRow.owner_id == owner_id.strip(),
            LeagueProfileRow.provider == provider.strip().lower(),
            LeagueProfileRow.provider_league_id == provider_league_id.strip(),
            LeagueProfileRow.season == season,
        )
    )
