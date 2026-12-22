"""Tenant-scoped immutable prediction and outcome persistence models."""
from __future__ import annotations

from datetime import datetime
from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, JSON, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.models import new_id


class PredictionRow(Base):
    __tablename__ = "predictions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    owner_id: Mapped[str] = mapped_column(String(160), index=True)
    prediction_key: Mapped[str] = mapped_column(String(200))
    league_id: Mapped[str] = mapped_column(String(160), index=True)
    season: Mapped[int] = mapped_column(index=True)
    week: Mapped[int] = mapped_column(index=True)
    season_type: Mapped[str] = mapped_column(String(8))
    subject_type: Mapped[str] = mapped_column(String(40))
    subject_id: Mapped[str] = mapped_column(String(160), index=True)
    position: Mapped[str] = mapped_column(String(12))
    prediction_type: Mapped[str] = mapped_column(String(40))
    scoring_format: Mapped[str] = mapped_column(String(40))
    predicted_value: Mapped[float] = mapped_column(Float)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    model_version: Mapped[str] = mapped_column(String(120))
    evidence_snapshot: Mapped[dict] = mapped_column(JSON)
    prediction_digest: Mapped[str] = mapped_column(String(64))
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    lock_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    kickoff_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        UniqueConstraint("owner_id", "prediction_key", name="uq_prediction_owner_key"),
    )


class PredictionOutcomeRow(Base):
    __tablename__ = "prediction_outcomes"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    prediction_id: Mapped[str] = mapped_column(
        ForeignKey("predictions.id", ondelete="RESTRICT"), unique=True, index=True
    )
    actual_value: Mapped[float] = mapped_column(Float)
    actual_source: Mapped[str] = mapped_column(String(120))
    source_record_id: Mapped[str] = mapped_column(String(200))
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    scored_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class StartSitDecisionRow(Base):
    __tablename__ = "start_sit_decisions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    owner_id: Mapped[str] = mapped_column(String(160), index=True)
    provider: Mapped[str] = mapped_column(String(40))
    league_id: Mapped[str] = mapped_column(String(160), index=True)
    season: Mapped[int] = mapped_column(index=True)
    week: Mapped[int] = mapped_column(index=True)
    season_type: Mapped[str] = mapped_column(String(8))
    recommended_player_id: Mapped[str] = mapped_column(String(160), index=True)
    alternative_player_id: Mapped[str] = mapped_column(String(160), index=True)
    recommended_projected_points: Mapped[float] = mapped_column(Float)
    alternative_projected_points: Mapped[float] = mapped_column(Float)
    decision_snapshot: Mapped[dict] = mapped_column(JSON)
    decision_digest: Mapped[str] = mapped_column(String(64))
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    __table_args__ = (UniqueConstraint("owner_id", "decision_digest", name="uq_start_sit_owner_digest"),)


class StartSitOutcomeRow(Base):
    __tablename__ = "start_sit_outcomes"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    decision_id: Mapped[str] = mapped_column(ForeignKey("start_sit_decisions.id", ondelete="RESTRICT"), unique=True)
    recommended_actual_points: Mapped[float] = mapped_column(Float)
    alternative_actual_points: Mapped[float] = mapped_column(Float)
    actual_source: Mapped[str] = mapped_column(String(120))
    source_record_id: Mapped[str] = mapped_column(String(200))
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    scored_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class WaiverDecisionRow(Base):
    __tablename__ = "waiver_decisions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    owner_id: Mapped[str] = mapped_column(String(160), index=True)
    provider: Mapped[str] = mapped_column(String(40))
    league_id: Mapped[str] = mapped_column(String(160), index=True)
    season: Mapped[int] = mapped_column(index=True)
    week: Mapped[int] = mapped_column(index=True)
    season_type: Mapped[str] = mapped_column(String(8))
    add_player_id: Mapped[str] = mapped_column(String(160), index=True)
    drop_player_id: Mapped[str] = mapped_column(String(160), index=True)
    add_projected_points: Mapped[float | None] = mapped_column(Float, nullable=True)
    drop_projected_points: Mapped[float | None] = mapped_column(Float, nullable=True)
    horizon_weeks: Mapped[int] = mapped_column(Integer)
    decision_snapshot: Mapped[dict] = mapped_column(JSON)
    decision_digest: Mapped[str] = mapped_column(String(64))
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class WaiverOutcomeRow(Base):
    __tablename__ = "waiver_outcomes"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    decision_id: Mapped[str] = mapped_column(ForeignKey("waiver_decisions.id", ondelete="RESTRICT"), index=True)
    acquired: Mapped[bool] = mapped_column(Boolean)
    add_actual_points: Mapped[float | None] = mapped_column(Float, nullable=True)
    drop_actual_points: Mapped[float | None] = mapped_column(Float, nullable=True)
    horizon_weeks: Mapped[int] = mapped_column(Integer)
    actual_source: Mapped[str] = mapped_column(String(120))
    source_record_id: Mapped[str] = mapped_column(String(200))
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    scored_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    __table_args__ = (UniqueConstraint("decision_id", "horizon_weeks", name="uq_waiver_outcome_horizon"),)


class PredictionCorrectionRow(Base):
    __tablename__ = "prediction_corrections"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    outcome_id: Mapped[str] = mapped_column(ForeignKey("prediction_outcomes.id", ondelete="RESTRICT"), index=True)
    owner_id: Mapped[str] = mapped_column(String(160), index=True)
    previous_value: Mapped[float] = mapped_column(Float)
    corrected_value: Mapped[float] = mapped_column(Float)
    correction_reason: Mapped[str] = mapped_column(Text)
    actual_source: Mapped[str] = mapped_column(String(120))
    source_record_id: Mapped[str] = mapped_column(String(200))
    correction_digest: Mapped[str] = mapped_column(String(64))
    corrected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    __table_args__ = (UniqueConstraint("outcome_id", "correction_digest", name="uq_prediction_correction_digest"),)


class UserOverrideRow(Base):
    __tablename__ = "user_lineup_overrides"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    owner_id: Mapped[str] = mapped_column(String(160), index=True)
    decision_id: Mapped[str] = mapped_column(ForeignKey("start_sit_decisions.id", ondelete="RESTRICT"), index=True)
    league_id: Mapped[str] = mapped_column(String(160), index=True)
    season: Mapped[int] = mapped_column(Integer)
    week: Mapped[int] = mapped_column(Integer)
    lineup_slot: Mapped[str] = mapped_column(String(20))
    original_player_id: Mapped[str] = mapped_column(String(160))
    override_player_id: Mapped[str] = mapped_column(String(160))
    reason: Mapped[str] = mapped_column(Text)
    override_digest: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    __table_args__ = (UniqueConstraint("decision_id", "override_digest", name="uq_lineup_override_digest"),)
