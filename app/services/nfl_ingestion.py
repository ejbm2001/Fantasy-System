"""Guarded, provider-neutral ingestion for NFL transaction and availability evidence.

A source must be explicitly enabled and declare support for the requested category.
This module normalizes and persists claims; it does not independently authenticate a
provider's truthfulness or fetch data from an external API.
"""

import json
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation

from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.models import EvidenceRow, NFLPlayerRow, SourceRegistryRow
from app.db.repositories import store_conflict, store_evidence
from app.services.integrity_firewall import (
    DEFAULT_FRESHNESS,
    AvailabilityState,
    EvidenceCategory,
    EvidenceConflict,
    EvidenceRecord,
    EvidenceState,
    TransactionState,
)
from app.services.nfl_provider_contract import (
    NormalizedNFLAvailability,
    NormalizedNFLTransaction,
)

from app.services.scenario_engine import (
    AvailabilityEvidence,
    OpponentWeaknessEvidence,
    PlayerUsageEvidence,
)


class NFLClaim(BaseModel):
    model_config = ConfigDict(extra="forbid")

    canonical_player_id: str = Field(min_length=1, max_length=160)
    category: EvidenceCategory
    value: str = Field(min_length=1, max_length=1000)
    provider_record_id: str = Field(min_length=1, max_length=160)
    state: EvidenceState = EvidenceState.INFERRED
    retrieved_at: datetime
    source_url: str | None = Field(default=None, max_length=500)
    payload_sha256: str | None = Field(default=None, pattern=r"^[a-fA-F0-9]{64}$")

    @field_validator("canonical_player_id", "value", "provider_record_id")
    @classmethod
    def strip_required(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("claim identifiers and value must not be blank")
        return value

    @field_validator("retrieved_at")
    @classmethod
    def require_aware_timestamp(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("retrieved_at must include a timezone")
        return value.astimezone(UTC)


_SUPPORTED_PLAYER_CATEGORIES = {
    EvidenceCategory.PLAYER_IDENTITY,
    EvidenceCategory.TEAM_ASSIGNMENT,
    EvidenceCategory.INJURY,
    EvidenceCategory.GAME_STATUS,
    EvidenceCategory.TRANSACTION,
    EvidenceCategory.DEPTH_CHART,
    EvidenceCategory.PROJECTION,
    EvidenceCategory.PLAYER_USAGE,
    EvidenceCategory.AVAILABILITY,
    EvidenceCategory.OPPONENT,
}
_NFL_TEAM_CODES = {
    "ARI",
    "ATL",
    "BAL",
    "BUF",
    "CAR",
    "CHI",
    "CIN",
    "CLE",
    "DAL",
    "DEN",
    "DET",
    "GB",
    "HOU",
    "IND",
    "JAX",
    "KC",
    "LAC",
    "LAR",
    "LV",
    "MIA",
    "MIN",
    "NE",
    "NO",
    "NYG",
    "NYJ",
    "PHI",
    "PIT",
    "SEA",
    "SF",
    "TB",
    "TEN",
    "WAS",
}
_DEPTH_CHART_ROLES = {"starter", "backup", "third_string", "rotational", "practice_squad"}


def _normalize_claim_value(category: EvidenceCategory, value: str, *, player_name: str) -> str:
    normalized = value.strip().lower().replace(" ", "_")
    if category == EvidenceCategory.INJURY and value.lstrip().startswith("{"):
        try:
            evidence = NormalizedNFLAvailability.model_validate(json.loads(value))
        except (json.JSONDecodeError, TypeError, ValueError) as exc:
            raise ValueError("structured injury evidence failed validation") from exc
        return json.dumps(evidence.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
    if category == EvidenceCategory.TRANSACTION and value.lstrip().startswith("{"):
        try:
            evidence = NormalizedNFLTransaction.model_validate(json.loads(value))
        except (json.JSONDecodeError, TypeError, ValueError) as exc:
            raise ValueError("structured transaction evidence failed validation") from exc
        return json.dumps(evidence.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
    if category == EvidenceCategory.PLAYER_IDENTITY:
        if normalized.replace("_", " ") != player_name.strip().lower():
            raise ValueError("player identity claim does not match the canonical player")
        return player_name.strip()
    if category in {EvidenceCategory.TEAM_ASSIGNMENT, EvidenceCategory.OPPONENT}:
        team = value.strip().upper()
        if team not in _NFL_TEAM_CODES:
            raise ValueError(
                "team assignment and opponent evidence must use a recognized NFL team code"
            )
        return team
    if category in {EvidenceCategory.INJURY, EvidenceCategory.GAME_STATUS}:
        non_confirming_states = {
            EvidenceState.NOT_REPORTED.value,
            EvidenceState.NOT_DECLARED_INACTIVE.value,
        }
        if normalized in non_confirming_states:
            return normalized
        return AvailabilityState(normalized).value
    if category == EvidenceCategory.TRANSACTION:
        if normalized in {item.value for item in TransactionState}:
            return TransactionState(normalized).value
        parts = normalized.split(":")
        if (
            len(parts) == 3
            and parts[0] == TransactionState.COMPLETED.value
            and parts[1]
            in {
                "released",
                "waived",
                "signed",
                "promoted",
                "elevated",
                "demoted",
                "traded",
            }
            and (parts[2] == "none" or parts[2].upper() in _NFL_TEAM_CODES)
        ):
            return f"completed:{parts[1]}:{parts[2].upper()}"
        raise ValueError("transaction evidence must be a recognized completed transaction")
    if category == EvidenceCategory.DEPTH_CHART:
        if normalized not in _DEPTH_CHART_ROLES:
            raise ValueError("depth chart value must be a recognized role")
        return normalized
    if category == EvidenceCategory.PROJECTION:
        try:
            projection = Decimal(value.strip())
        except InvalidOperation as exc:
            raise ValueError("projection evidence must be numeric") from exc
        if not projection.is_finite() or projection < 0:
            raise ValueError("projection evidence must be finite and non-negative")
        return str(projection.normalize())
    raise ValueError("unsupported player evidence category")


def _normalize_projection_value(
    value: str,
    *,
    player_id: str,
    provider_record_id: str,
    retrieved_at: datetime,
) -> str:
    """Validate a scoped projection payload and preserve its scoring metadata."""
    try:
        payload = json.loads(value)
    except (TypeError, json.JSONDecodeError) as exc:
        raise ValueError("projection evidence must be a structured JSON object") from exc
    if not isinstance(payload, dict):
        raise ValueError("projection evidence must be a structured JSON object")
    if payload.get("player_id") != player_id:
        raise ValueError("projection evidence player identity does not match the canonical player")

    season = payload.get("season")
    week = payload.get("week")
    season_type = str(payload.get("season_type", "")).strip().upper()
    if isinstance(season, bool) or not isinstance(season, int) or not 2000 <= season <= 2100:
        raise ValueError("projection season must be a valid NFL season")
    if isinstance(week, bool) or not isinstance(week, int) or not 1 <= week <= 22:
        raise ValueError("projection week must be between 1 and 22")
    if season_type not in {"REG", "POST"}:
        raise ValueError("projection season_type must be REG or POST")

    record_parts = provider_record_id.split(":")
    if len(record_parts) < 4 or record_parts[0] != "projection":
        raise ValueError("projection provider record ID must include season and week scope")
    record_season = record_parts[1]
    try:
        record_week = int(record_parts[2])
    except ValueError as exc:
        raise ValueError("projection provider record ID has an invalid week") from exc
    if record_season != f"{season}{season_type}" or record_week != week:
        raise ValueError("projection payload does not match its provider record scope")

    scoring_format = payload.get("scoring_format")
    if scoring_format is not None:
        scoring_format = str(scoring_format).strip().lower()
        if scoring_format not in {"ppr", "half_ppr", "non_ppr", "custom"}:
            raise ValueError("projection scoring_format is not supported")

    raw_points = payload.get("projected_points")
    if isinstance(raw_points, bool):
        raise ValueError("projection points must be numeric")
    try:
        points = Decimal(str(raw_points))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValueError("projection points must be numeric") from exc
    if not points.is_finite() or points < 0:
        raise ValueError("projection points must be finite and non-negative")

    raw_deviation = payload.get("standard_deviation")
    deviation = None
    if raw_deviation is not None:
        if isinstance(raw_deviation, bool):
            raise ValueError("projection standard deviation must be numeric")
        try:
            deviation_decimal = Decimal(str(raw_deviation))
        except (InvalidOperation, TypeError, ValueError) as exc:
            raise ValueError("projection standard deviation must be numeric") from exc
        if not deviation_decimal.is_finite() or deviation_decimal <= 0 or deviation_decimal > 40:
            raise ValueError("projection standard deviation must be finite and between 0 and 40")
        deviation = float(deviation_decimal)

    normalized = {
        "player_id": player_id,
        "season": season,
        "season_type": season_type,
        "week": week,
        "scoring_format": scoring_format,
        "projected_points": float(points),
        "standard_deviation": deviation,
    }
    for field in ("kickoff_at", "published_at"):
        raw_timestamp = payload.get(field)
        if raw_timestamp is None:
            continue
        if not isinstance(raw_timestamp, str) or not raw_timestamp.strip():
            raise ValueError(f"projection {field} must be an ISO timestamp")
        try:
            timestamp = datetime.fromisoformat(raw_timestamp.strip().replace("Z", "+00:00"))
        except ValueError as exc:
            raise ValueError(f"projection {field} must be an ISO timestamp") from exc
        if timestamp.tzinfo is None or timestamp.utcoffset() is None:
            raise ValueError(f"projection {field} must include a timezone")
        timestamp = timestamp.astimezone(UTC)
        if field == "published_at" and timestamp > retrieved_at:
            raise ValueError("projection published_at cannot be later than retrieved_at")
        normalized[field] = timestamp.isoformat()

    provider_version = payload.get("provider_version")
    if provider_version is not None:
        if not isinstance(provider_version, str) or not provider_version.strip():
            raise ValueError("projection provider_version must be a non-empty string")
        normalized["provider_version"] = provider_version.strip()
    return json.dumps(normalized, sort_keys=True, separators=(",", ":"))


def _normalize_structured_player_value(
    category: EvidenceCategory,
    value: str,
    *,
    player_id: str,
    provider: str,
    provider_record_id: str,
    retrieved_at: datetime,
) -> str:
    try:
        payload = json.loads(value)
    except json.JSONDecodeError as exc:
        raise ValueError("structured player evidence must be valid JSON") from exc
    if not isinstance(payload, dict):
        raise ValueError("structured player evidence must be a JSON object")

    if category == EvidenceCategory.PLAYER_USAGE:
        evidence_model = PlayerUsageEvidence
    else:
        evidence_model = AvailabilityEvidence
    evidence = evidence_model.model_validate(
        {
            **payload,
            "player_id": player_id,
            "source": provider,
            "source_record_id": provider_record_id,
            "retrieved_at": retrieved_at,
        }
    )
    return json.dumps(
        evidence.model_dump(exclude={"player_id", "source", "source_record_id", "retrieved_at"}),
        sort_keys=True,
        separators=(",", ":"),
    )


def ingest_nfl_claim(
    session: Session,
    *,
    source_key: str,
    claim: NFLClaim,
    now: datetime | None = None,
) -> EvidenceRow:
    """Persist a claim only from an enabled, category-authorized source and known player."""
    current = now or datetime.now(UTC)
    if current.tzinfo is None or current.utcoffset() is None:
        raise ValueError("now must include a timezone")
    current = current.astimezone(UTC)
    source = session.scalar(
        select(SourceRegistryRow).where(
            SourceRegistryRow.provider_key == source_key.strip().lower()
        )
    )
    if source is None or not source.enabled:
        raise PermissionError("evidence source is not enabled")
    if claim.category.value not in source.supported_categories:
        raise PermissionError("source is not authorized for this evidence category")
    if claim.category not in _SUPPORTED_PLAYER_CATEGORIES:
        raise ValueError("unsupported NFL player evidence category")
    if claim.retrieved_at > current:
        raise ValueError("claim timestamp cannot be in the future")
    max_age = DEFAULT_FRESHNESS.get(claim.category)
    if max_age is None or current - claim.retrieved_at > max_age:
        raise ValueError("claim is stale and cannot enter the current evidence stream")
    player = session.get(NFLPlayerRow, claim.canonical_player_id)
    if player is None:
        raise ValueError("claim references an unknown canonical NFL player")
    if claim.category == EvidenceCategory.INJURY and claim.value.lstrip().startswith("{"):
        try:
            structured = NormalizedNFLAvailability.model_validate(json.loads(claim.value))
        except (json.JSONDecodeError, TypeError, ValueError) as exc:
            raise ValueError("structured injury evidence failed validation") from exc
        if (
            structured.canonical_player_id != claim.canonical_player_id
            or structured.provider_record_id != claim.provider_record_id
            or structured.retrieved_at != claim.retrieved_at
        ):
            raise ValueError("structured injury identity or retrieval metadata does not match claim")
        normalized_value = json.dumps(
            structured.model_dump(mode="json"), sort_keys=True, separators=(",", ":")
        )
    elif claim.category == EvidenceCategory.TRANSACTION and claim.value.lstrip().startswith("{"):
        try:
            structured = NormalizedNFLTransaction.model_validate(json.loads(claim.value))
        except (json.JSONDecodeError, TypeError, ValueError) as exc:
            raise ValueError("structured transaction evidence failed validation") from exc
        if (
            structured.canonical_player_id != claim.canonical_player_id
            or structured.provider_record_id != claim.provider_record_id
            or structured.retrieved_at != claim.retrieved_at
        ):
            raise ValueError("structured transaction identity or retrieval metadata does not match claim")
        normalized_value = json.dumps(
            structured.model_dump(mode="json"), sort_keys=True, separators=(",", ":")
        )
    elif claim.category == EvidenceCategory.PROJECTION:
        normalized_value = _normalize_projection_value(
            claim.value,
            player_id=claim.canonical_player_id,
            provider_record_id=claim.provider_record_id,
            retrieved_at=claim.retrieved_at,
        )
    elif claim.category in {EvidenceCategory.PLAYER_USAGE, EvidenceCategory.AVAILABILITY}:
        normalized_value = _normalize_structured_player_value(
            claim.category,
            claim.value,
            player_id=claim.canonical_player_id,
            provider=source.provider_key,
            provider_record_id=claim.provider_record_id,
            retrieved_at=claim.retrieved_at,
        )
    else:
        normalized_value = _normalize_claim_value(
            claim.category, claim.value, player_name=player.full_name
        )
    record = EvidenceRecord(
        entity_type="player",
        entity_id=claim.canonical_player_id,
        category=claim.category,
        value=normalized_value,
        provider=source.provider_key,
        provider_record_id=claim.provider_record_id,
        state=claim.state,
        retrieved_at=claim.retrieved_at,
        source_url=claim.source_url,
        payload_sha256=claim.payload_sha256,
    )

    # The database unique index closes the race left by the fast-path lookup.
    existing = session.scalar(
        select(EvidenceRow).where(
            EvidenceRow.provider == record.provider,
            EvidenceRow.provider_record_id == record.provider_record_id,
            EvidenceRow.entity_type == record.entity_type,
            EvidenceRow.entity_id == record.entity_id,
            EvidenceRow.category == record.category.value,
        )
    )

    def verify_replay(row: EvidenceRow) -> EvidenceRow:
        timestamp = row.retrieved_at
        if timestamp.tzinfo is None:
            timestamp = timestamp.replace(tzinfo=UTC)
        same_payload = (
            row.value == record.value
            and row.state == record.state.value
            # Projection records may be fetched repeatedly after publication.
            # Retrieval time is observation metadata, not provider payload identity.
            and (
                record.category == EvidenceCategory.PROJECTION
                or timestamp.astimezone(UTC) == record.retrieved_at.astimezone(UTC)
            )
            and row.source_url == record.source_url
            and row.payload_sha256 == record.payload_sha256
        )
        if not same_payload:
            raise ValueError(
                "provider record ID was reused with different claim content; manual review required"
            )
        return row

    if existing is not None:
        return verify_replay(existing)

    # A savepoint lets a concurrent unique-key loser recover without poisoning
    # the caller's outer transaction.
    try:
        with session.begin_nested():
            stored = store_evidence(session, record)
    except IntegrityError:
        winner = session.scalar(
            select(EvidenceRow).where(
                EvidenceRow.provider == record.provider,
                EvidenceRow.provider_record_id == record.provider_record_id,
                EvidenceRow.entity_type == record.entity_type,
                EvidenceRow.entity_id == record.entity_id,
                EvidenceRow.category == record.category.value,
            )
        )
        if winner is None:
            raise
        return verify_replay(winner)
    cutoff = current - max_age
    prior = session.scalars(
        select(EvidenceRow).where(
            EvidenceRow.entity_type == "player",
            EvidenceRow.entity_id == claim.canonical_player_id,
            EvidenceRow.category == claim.category.value,
            EvidenceRow.state == EvidenceState.VERIFIED.value,
            EvidenceRow.retrieved_at >= cutoff,
        )
    ).all()
    if record.state == EvidenceState.VERIFIED:
        disagreements = [row for row in prior if row.value != record.value]
        if disagreements:
            store_conflict(
                session,
                EvidenceConflict(
                    entity_type="player",
                    entity_id=claim.canonical_player_id,
                    category=claim.category,
                    values=sorted({record.value, *(row.value for row in disagreements)}),
                    providers=sorted({record.provider, *(row.provider for row in disagreements)}),
                    detected_at=current,
                ),
            )
    return stored




def ingest_nfl_availability(
    session: Session,
    *,
    source_key: str,
    availability: NormalizedNFLAvailability,
    state: EvidenceState = EvidenceState.INFERRED,
    source_url: str | None = None,
    now: datetime | None = None,
) -> EvidenceRow:
    """Ingest a normalized injury snapshot through the guarded claim path."""
    if state != EvidenceState.INFERRED:
        raise PermissionError("provider injury snapshots cannot be promoted to verified evidence")
    claim = NFLClaim(
        canonical_player_id=availability.canonical_player_id,
        category=EvidenceCategory.INJURY,
        value=json.dumps(availability.model_dump(mode="json"), sort_keys=True, separators=(",", ":")),
        provider_record_id=availability.provider_record_id,
        state=state,
        retrieved_at=availability.retrieved_at,
        source_url=source_url,
    )
    return ingest_nfl_claim(session, source_key=source_key, claim=claim, now=now)


def ingest_nfl_transaction(
    session: Session,
    *,
    source_key: str,
    transaction: NormalizedNFLTransaction,
    state: EvidenceState = EvidenceState.INFERRED,
    source_url: str | None = None,
    now: datetime | None = None,
) -> EvidenceRow:
    """Ingest transaction details without upgrading reported events to verified."""
    if state != EvidenceState.INFERRED:
        raise PermissionError("provider transaction events cannot be promoted to verified evidence")
    claim = NFLClaim(
        canonical_player_id=transaction.canonical_player_id,
        category=EvidenceCategory.TRANSACTION,
        value=json.dumps(transaction.model_dump(mode="json"), sort_keys=True, separators=(",", ":")),
        provider_record_id=transaction.provider_record_id,
        state=state,
        retrieved_at=transaction.retrieved_at,
        source_url=source_url,
    )
    return ingest_nfl_claim(session, source_key=source_key, claim=claim, now=now)


class NFLTeamClaim(BaseModel):
    model_config = ConfigDict(extra="forbid")

    team: str = Field(min_length=2, max_length=3)
    category: EvidenceCategory
    value: str = Field(min_length=1, max_length=1000)
    provider_record_id: str = Field(min_length=1, max_length=160)
    state: EvidenceState = EvidenceState.INFERRED
    retrieved_at: datetime
    source_url: str | None = Field(default=None, max_length=500)
    payload_sha256: str | None = Field(default=None, pattern=r"^[a-fA-F0-9]{64}$")

    @field_validator("team", "value", "provider_record_id")
    @classmethod
    def strip_required(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("team, value and provider record ID must not be blank")
        return value

    @field_validator("team")
    @classmethod
    def normalize_team(cls, value: str) -> str:
        team = value.strip().upper()
        if team not in _NFL_TEAM_CODES:
            raise ValueError("team must be a recognized NFL team code")
        return team

    @field_validator("retrieved_at")
    @classmethod
    def require_aware_timestamp(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("retrieved_at must include a timezone")
        return value.astimezone(UTC)


def ingest_nfl_team_claim(
    session: Session,
    *,
    source_key: str,
    claim: NFLTeamClaim,
    now: datetime | None = None,
) -> EvidenceRow:
    """Persist structured opponent-defense evidence for a verified NFL team identity."""
    current = now or datetime.now(UTC)
    if current.tzinfo is None or current.utcoffset() is None:
        raise ValueError("now must include a timezone")
    current = current.astimezone(UTC)
    if claim.category != EvidenceCategory.OPPONENT_DEFENSE:
        raise ValueError("NFL team ingestion currently supports opponent_defense only")
    source = session.scalar(
        select(SourceRegistryRow).where(
            SourceRegistryRow.provider_key == source_key.strip().lower()
        )
    )
    if source is None or not source.enabled:
        raise PermissionError("evidence source is not enabled")
    if claim.category.value not in source.supported_categories:
        raise PermissionError("source is not authorized for this evidence category")
    max_age = DEFAULT_FRESHNESS.get(claim.category)
    if claim.retrieved_at > current:
        raise ValueError("claim timestamp cannot be in the future")
    if max_age is None or current - claim.retrieved_at > max_age:
        raise ValueError("claim is stale and cannot enter the current evidence stream")
    try:
        payload = json.loads(claim.value)
    except json.JSONDecodeError as exc:
        raise ValueError("opponent defense evidence must be valid JSON") from exc
    if not isinstance(payload, dict):
        raise ValueError("opponent defense evidence must be a JSON object")
    evidence = OpponentWeaknessEvidence.model_validate(
        {
            **payload,
            "team": claim.team,
            "source": source.provider_key,
            "source_record_id": claim.provider_record_id,
            "retrieved_at": claim.retrieved_at,
        }
    )
    normalized_value = json.dumps(
        evidence.model_dump(exclude={"team", "source", "source_record_id", "retrieved_at"}),
        sort_keys=True,
        separators=(",", ":"),
    )
    record = EvidenceRecord(
        entity_type="team",
        entity_id=claim.team,
        category=claim.category,
        value=normalized_value,
        provider=source.provider_key,
        provider_record_id=claim.provider_record_id,
        state=claim.state,
        retrieved_at=claim.retrieved_at,
        source_url=claim.source_url,
        payload_sha256=claim.payload_sha256,
    )
    stored = store_evidence(session, record)
    if record.state == EvidenceState.VERIFIED:
        cutoff = current - max_age
        prior = session.scalars(
            select(EvidenceRow).where(
                EvidenceRow.entity_type == "team",
                EvidenceRow.entity_id == claim.team,
                EvidenceRow.category == claim.category.value,
                EvidenceRow.state == EvidenceState.VERIFIED.value,
                EvidenceRow.retrieved_at >= cutoff,
                EvidenceRow.id != stored.id,
            )
        ).all()
        disagreements = [row for row in prior if row.value != record.value]
        if disagreements:
            store_conflict(
                session,
                EvidenceConflict(
                    entity_type="team",
                    entity_id=claim.team,
                    category=claim.category,
                    values=sorted({record.value, *(row.value for row in disagreements)}),
                    providers=sorted({record.provider, *(row.provider for row in disagreements)}),
                    detected_at=current,
                ),
            )
    return stored
