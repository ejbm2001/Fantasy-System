"""Append-only prediction and separately recorded outcome tables."""

from datetime import datetime
from uuid import uuid4

from sqlalchemy import JSON, DateTime, Float, ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


def _new_id() -> str:
    return str(uuid4())


class PredictionRow(Base):
    """Immutable forecast snapshot; outcomes live in a separate table."""

    __tablename__ = "prediction_records"
    __table_args__ = (
        UniqueConstraint("owner_id", "prediction_key", name="uq_prediction_owner_key"),
        Index("ix_prediction_scope", "owner_id", "season", "week", "prediction_type"),
        Index("ix_prediction_subject", "subject_type", "subject_id", "season", "week"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    owner_id: Mapped[str] = mapped_column(String(160), nullable=False)
    prediction_key: Mapped[str] = mapped_column(String(200), nullable=False)
    league_id: Mapped[str | None] = mapped_column(String(160))
    season: Mapped[int] = mapped_column(nullable=False)
    week: Mapped[int] = mapped_column(nullable=False)
    season_type: Mapped[str] = mapped_column(String(8), nullable=False, default="REG")
    subject_type: Mapped[str] = mapped_column(String(24), nullable=False)
    subject_id: Mapped[str] = mapped_column(String(160), nullable=False)
    position: Mapped[str | None] = mapped_column(String(8))
    prediction_type: Mapped[str] = mapped_column(String(32), nullable=False)
    scoring_format: Mapped[str | None] = mapped_column(String(40))
    predicted_value: Mapped[float] = mapped_column(Float, nullable=False)
    confidence: Mapped[float | None] = mapped_column(Float)
    model_version: Mapped[str] = mapped_column(String(80), nullable=False)
    evidence_snapshot: Mapped[dict] = mapped_column(JSON, nullable=False)
    prediction_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    lock_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    kickoff_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class PredictionOutcomeRow(Base):
    """One immutable actual result per prediction, with source provenance."""

    __tablename__ = "prediction_outcomes"
    __table_args__ = (
        UniqueConstraint("prediction_id", name="uq_prediction_outcome_once"),
        Index("ix_prediction_outcome_source", "actual_source", "retrieved_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    prediction_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("prediction_records.id", ondelete="RESTRICT"), nullable=False
    )
    actual_value: Mapped[float] = mapped_column(Float, nullable=False)
    actual_source: Mapped[str] = mapped_column(String(120), nullable=False)
    source_record_id: Mapped[str] = mapped_column(String(200), nullable=False)
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    scored_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
