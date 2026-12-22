"""Strict loader for persisted, verified SportsDataIO player projections."""
from __future__ import annotations
import json
from dataclasses import dataclass
from datetime import datetime, timedelta, UTC
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.db.models import EvidenceRow
from app.services.decision_engine import ScoringFormat
from app.services.integrity_firewall import EvidenceCategory, EvidenceState


@dataclass(frozen=True)
class VerifiedPlayerProjection:
    player_id: str
    projected_points: float
    standard_deviation: float | None
    scoring_format: str
    season: int
    season_type: str
    week: int
    source: str
    source_record_id: str
    retrieved_at: datetime
    kickoff_at: datetime | None


def load_verified_player_projection(
    session: Session, *, player_id: str, season: int, week: int,
    season_type: str, scoring_format: ScoringFormat, now: datetime,
    max_age: timedelta = timedelta(hours=24),
) -> VerifiedPlayerProjection:
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("current time must be timezone-aware")
    if max_age.total_seconds() <= 0:
        raise ValueError("maximum evidence age must be positive")
    rows = session.scalars(select(EvidenceRow).where(
        EvidenceRow.entity_id == player_id,
        EvidenceRow.category == EvidenceCategory.PROJECTION.value,
        EvidenceRow.state == EvidenceState.VERIFIED.value,
    ).order_by(EvidenceRow.retrieved_at.desc())).all()
    for row in rows:
        retrieved = row.retrieved_at
        if retrieved.tzinfo is None:
            retrieved = retrieved.replace(tzinfo=UTC)
        if retrieved > now or now - retrieved > max_age:
            continue
        try:
            payload = json.loads(row.value)
        except (TypeError, ValueError):
            continue
        if (
            payload.get("season") != season
            or payload.get("week") != week
            or payload.get("season_type") != season_type
            or payload.get("scoring_format") != scoring_format.value
            or payload.get("player_id") != player_id
        ):
            continue
        points = payload.get("projected_points")
        if isinstance(points, bool) or not isinstance(points, (int, float)):
            continue
        kickoff = payload.get("kickoff_at")
        kickoff_at = datetime.fromisoformat(kickoff) if kickoff else None
        return VerifiedPlayerProjection(
            player_id=player_id, projected_points=float(points),
            standard_deviation=payload.get("standard_deviation"),
            scoring_format=scoring_format.value, season=season,
            season_type=season_type, week=week, source=row.provider,
            source_record_id=row.source_record_id, retrieved_at=retrieved,
            kickoff_at=kickoff_at,
        )
    raise ValueError("no fresh, verified projection matches the requested player and scoring context")
