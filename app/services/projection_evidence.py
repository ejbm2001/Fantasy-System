"""Load player projections only from authorized, current, format-matched evidence."""

import json
import math
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import EvidenceRow, PlayerCrosswalkRow, SourceRegistryRow
from app.services.source_governance import evaluate_source_eligibility
from app.services.decision_engine import PlayerProjection, ScoringFormat
from app.services.integrity_firewall import (
    DEFAULT_FRESHNESS,
    EvidenceCategory,
    EvidenceRecord,
    EvidenceState,
    evidence_is_current,
)


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def load_verified_player_projection(
    session: Session,
    *,
    player_id: str,
    season: int,
    week: int,
    season_type: str,
    scoring_format: ScoringFormat | str,
    now: datetime | None = None,
) -> PlayerProjection:
    """Resolve one projection from persisted evidence without trusting request values.

    The evidence must identify the exact player, season, week and scoring format.
    Legacy numeric-only projection rows are deliberately rejected because their
    scoring format cannot be established. Missing uncertainty is preserved as None;
    the caller must not manufacture a probability from an assumed standard deviation.
    """
    canonical_id = player_id.strip()
    if not canonical_id:
        raise ValueError("player_id must not be blank")
    checked_at = _utc(now or datetime.now(UTC))
    normalized_season_type = season_type.strip().upper()
    if normalized_season_type not in {"REG", "POST"}:
        raise ValueError("season_type must be REG or POST")
    try:
        expected_format = ScoringFormat(scoring_format)
    except ValueError as exc:
        raise ValueError("unsupported scoring format") from exc

    crosswalks = session.scalars(
        select(PlayerCrosswalkRow).where(PlayerCrosswalkRow.canonical_player_id == canonical_id)
    ).all()
    expected_record_ids = {
        row.provider.strip().lower(): (
            f"projection:{season}{normalized_season_type}:{week}:{row.provider_player_id}"
        )
        for row in crosswalks
    }
    if not expected_record_ids:
        raise ValueError("player has no provider projection identity crosswalk")

    rows = session.scalars(
        select(EvidenceRow).where(
            EvidenceRow.entity_type == "player",
            EvidenceRow.entity_id == canonical_id,
            EvidenceRow.category == EvidenceCategory.PROJECTION.value,
        )
    ).all()
    source_keys = {row.provider.strip().lower() for row in rows}
    sources = (
        session.scalars(
            select(SourceRegistryRow).where(SourceRegistryRow.provider_key.in_(source_keys))
        ).all()
        if source_keys
        else []
    )
    source_by_key = {row.provider_key: row for row in sources}

    usable: list[tuple[EvidenceRow, dict]] = []
    for row in rows:
        provider_key = row.provider.strip().lower()
        if row.provider_record_id != expected_record_ids.get(provider_key):
            continue
        source = source_by_key.get(provider_key)
        if (
            source is None
            or not source.enabled
            or EvidenceCategory.PROJECTION.value not in source.supported_categories
        ):
            continue
        source_policy = evaluate_source_eligibility(
            session,
            provider_key=provider_key,
            category=EvidenceCategory.PROJECTION.value,
            entity_type=row.entity_type,
            observed_at=row.observed_at,
            retrieved_at=row.retrieved_at,
            now=checked_at,
        )
        if not source_policy.eligible:
            continue
        record = EvidenceRecord(
            entity_type=row.entity_type,
            entity_id=row.entity_id,
            category=EvidenceCategory.PROJECTION,
            value=row.value,
            provider=row.provider,
            provider_record_id=row.provider_record_id,
            state=row.state,
            retrieved_at=_utc(row.retrieved_at),
            source_url=row.source_url,
            payload_sha256=row.payload_sha256,
        )
        if record.state != EvidenceState.VERIFIED:
            continue
        if not evidence_is_current(record, now=checked_at, policies=DEFAULT_FRESHNESS):
            continue
        try:
            payload = json.loads(row.value)
        except (TypeError, json.JSONDecodeError) as exc:
            message = "projection evidence lacks structured scoring-format metadata"
            raise ValueError(message) from exc
        if not isinstance(payload, dict):
            raise ValueError("projection evidence lacks structured scoring-format metadata")
        if payload.get("player_id") != canonical_id:
            raise ValueError("projection evidence player identity does not match its record")
        if payload.get("season") != season:
            raise ValueError("projection evidence season does not match the requested season")
        if payload.get("week") != week:
            raise ValueError("projection evidence week does not match the requested week")
        if str(payload.get("season_type", "")).upper() != normalized_season_type:
            raise ValueError("projection evidence season type does not match the request")
        if str(payload.get("scoring_format", "")).lower() != expected_format.value:
            raise ValueError("projection evidence scoring format does not match the league")
        points = payload.get("projected_points")
        if (
            isinstance(points, bool)
            or not isinstance(points, (int, float))
            or not math.isfinite(points)
        ):
            raise ValueError("projection evidence points must be a finite number")
        deviation = payload.get("standard_deviation")
        if deviation is not None and (
            isinstance(deviation, bool)
            or not isinstance(deviation, (int, float))
            or not math.isfinite(deviation)
            or deviation <= 0
            or deviation > 40
        ):
            raise ValueError("projection standard deviation must be finite and between 0 and 40")
        kickoff_raw = payload.get("kickoff_at")
        kickoff_at = None
        if kickoff_raw is not None:
            if not isinstance(kickoff_raw, str):
                raise ValueError("projection kickoff_at must be a timezone-aware ISO timestamp")
            try:
                kickoff_at = datetime.fromisoformat(kickoff_raw.replace("Z", "+00:00"))
            except ValueError as exc:
                raise ValueError(
                    "projection kickoff_at must be a timezone-aware ISO timestamp"
                ) from exc
            if kickoff_at.tzinfo is None or kickoff_at.utcoffset() is None:
                raise ValueError("projection kickoff_at must include a timezone")
            kickoff_at = _utc(kickoff_at)
        usable.append((row, payload, kickoff_at))

    if not usable:
        raise ValueError(
            "no current, verified, authorized projection exists for this player, "
            "week and scoring format"
        )

    # Provider disagreement about kickoff is as consequential as disagreement
    # about points: never select a timestamp by silently preferring the newest row.
    projection_values = {
        (
            float(payload["projected_points"]),
            None
            if payload.get("standard_deviation") is None
            else float(payload["standard_deviation"]),
            kickoff_at,
        )
        for _, payload, kickoff_at in usable
    }
    if len(projection_values) != 1:
        raise ValueError("conflicting current projection or kickoff evidence requires review")

    selected_row, selected_payload, kickoff_at = max(
        usable,
        key=lambda item: _utc(item[0].retrieved_at),
    )
    return PlayerProjection(
        player_id=canonical_id,
        projected_points=float(selected_payload["projected_points"]),
        standard_deviation=selected_payload.get("standard_deviation"),
        source=selected_row.provider,
        source_record_id=selected_row.provider_record_id,
        retrieved_at=_utc(selected_row.retrieved_at),
        kickoff_at=kickoff_at,
    )
