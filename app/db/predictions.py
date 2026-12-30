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


class StartSitDecisionRow(Base):
    """Immutable pre-kickoff start/sit choice and the eligible alternative."""

    __tablename__ = "start_sit_decisions"
    __table_args__ = (
        UniqueConstraint("owner_id", "decision_key", name="uq_start_sit_owner_key"),
        Index("ix_start_sit_scope", "owner_id", "season", "week", "league_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    owner_id: Mapped[str] = mapped_column(String(160), nullable=False)
    decision_key: Mapped[str] = mapped_column(String(200), nullable=False)
    league_id: Mapped[str] = mapped_column(String(160), nullable=False)
    league_configuration_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    league_truth_verified: Mapped[bool] = mapped_column(nullable=False)
    season: Mapped[int] = mapped_column(nullable=False)
    week: Mapped[int] = mapped_column(nullable=False)
    season_type: Mapped[str] = mapped_column(String(8), nullable=False, default="REG")
    lineup_slot: Mapped[str] = mapped_column(String(24), nullable=False)
    scoring_format: Mapped[str] = mapped_column(String(40), nullable=False)
    recommended_player_id: Mapped[str] = mapped_column(String(160), nullable=False)
    alternative_player_id: Mapped[str] = mapped_column(String(160), nullable=False)
    recommended_position: Mapped[str | None] = mapped_column(String(8))
    alternative_position: Mapped[str | None] = mapped_column(String(8))
    recommended_eligibility_verified: Mapped[bool] = mapped_column(nullable=False)
    alternative_eligibility_verified: Mapped[bool] = mapped_column(nullable=False)
    recommended_projected_points: Mapped[float] = mapped_column(Float, nullable=False)
    alternative_projected_points: Mapped[float] = mapped_column(Float, nullable=False)
    confidence: Mapped[float | None] = mapped_column(Float)
    model_version: Mapped[str] = mapped_column(String(80), nullable=False)
    roster_snapshot: Mapped[dict] = mapped_column(JSON, nullable=False)
    evidence_snapshot: Mapped[dict] = mapped_column(JSON, nullable=False)
    decision_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    lock_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    recommended_kickoff_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    alternative_kickoff_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )


class StartSitDecisionOutcomeRow(Base):
    """Immutable paired actual results for one start/sit decision."""

    __tablename__ = "start_sit_decision_outcomes"
    __table_args__ = (
        UniqueConstraint("decision_id", name="uq_start_sit_outcome_once"),
        Index("ix_start_sit_outcome_source", "recommended_actual_source", "scored_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    decision_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("start_sit_decisions.id", ondelete="RESTRICT"),
        nullable=False,
    )
    recommended_actual_points: Mapped[float] = mapped_column(Float, nullable=False)
    alternative_actual_points: Mapped[float] = mapped_column(Float, nullable=False)
    recommended_actual_source: Mapped[str] = mapped_column(String(120), nullable=False)
    alternative_actual_source: Mapped[str] = mapped_column(String(120), nullable=False)
    recommended_source_record_id: Mapped[str] = mapped_column(String(200), nullable=False)
    alternative_source_record_id: Mapped[str] = mapped_column(String(200), nullable=False)
    recommended_retrieved_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    alternative_retrieved_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    scored_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class WaiverDecisionRow(Base):
    """Immutable pre-deadline waiver add/drop recommendation and roster context."""

    __tablename__ = "waiver_decisions"
    __table_args__ = (
        UniqueConstraint("owner_id", "decision_key", name="uq_waiver_owner_key"),
        Index("ix_waiver_scope", "owner_id", "season", "week", "league_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    owner_id: Mapped[str] = mapped_column(String(160), nullable=False)
    decision_key: Mapped[str] = mapped_column(String(200), nullable=False)
    league_id: Mapped[str] = mapped_column(String(160), nullable=False)
    league_configuration_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    season: Mapped[int] = mapped_column(nullable=False)
    week: Mapped[int] = mapped_column(nullable=False)
    add_player_id: Mapped[str] = mapped_column(String(160), nullable=False)
    drop_player_id: Mapped[str] = mapped_column(String(160), nullable=False)
    waiver_priority: Mapped[int | None] = mapped_column()
    move_intent: Mapped[str] = mapped_column(String(20), nullable=False)
    short_term_weeks: Mapped[int] = mapped_column(nullable=False, default=1)
    model_version: Mapped[str] = mapped_column(String(80), nullable=False)
    add_projected_points: Mapped[float] = mapped_column(Float, nullable=False)
    drop_projected_points: Mapped[float] = mapped_column(Float, nullable=False)
    roster_snapshot: Mapped[dict] = mapped_column(JSON, nullable=False)
    evidence_snapshot: Mapped[dict] = mapped_column(JSON, nullable=False)
    decision_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    waiver_deadline_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class WaiverDecisionOutcomeRow(Base):
    """Immutable acquisition result and paired player value for a time horizon."""

    __tablename__ = "waiver_decision_outcomes"
    __table_args__ = (
        UniqueConstraint("decision_id", "horizon_weeks", name="uq_waiver_outcome_horizon"),
        Index("ix_waiver_outcome_decision", "decision_id", "horizon_weeks"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    decision_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("waiver_decisions.id", ondelete="RESTRICT"), nullable=False
    )
    acquisition_status: Mapped[str] = mapped_column(String(20), nullable=False)
    acquisition_source: Mapped[str] = mapped_column(String(120), nullable=False)
    acquisition_record_id: Mapped[str] = mapped_column(String(200), nullable=False)
    horizon_weeks: Mapped[int] = mapped_column(nullable=False)
    add_actual_points: Mapped[float | None] = mapped_column(Float)
    drop_actual_points: Mapped[float | None] = mapped_column(Float)
    add_actual_source: Mapped[str | None] = mapped_column(String(120))
    drop_actual_source: Mapped[str | None] = mapped_column(String(120))
    add_source_record_id: Mapped[str | None] = mapped_column(String(200))
    drop_source_record_id: Mapped[str | None] = mapped_column(String(200))
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    scored_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class ProbabilityForecastRow(Base):
    """Immutable, explicit event-probability forecast; confidence is not probability."""

    __tablename__ = "probability_forecasts"
    __table_args__ = (
        UniqueConstraint("owner_id", "forecast_key", name="uq_probability_owner_key"),
        Index("ix_probability_scope", "owner_id", "event_type", "season", "week"),
        Index("ix_probability_subject", "subject_type", "subject_id", "event_cutoff_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    owner_id: Mapped[str] = mapped_column(String(160), nullable=False)
    forecast_key: Mapped[str] = mapped_column(String(200), nullable=False)
    league_id: Mapped[str | None] = mapped_column(String(160))
    season: Mapped[int | None] = mapped_column()
    week: Mapped[int | None] = mapped_column()
    season_type: Mapped[str | None] = mapped_column(String(8))
    event_type: Mapped[str] = mapped_column(String(48), nullable=False)
    event_definition_version: Mapped[str] = mapped_column(String(40), nullable=False)
    event_description: Mapped[str] = mapped_column(String(500), nullable=False)
    subject_type: Mapped[str] = mapped_column(String(32), nullable=False)
    subject_id: Mapped[str] = mapped_column(String(160), nullable=False)
    probability: Mapped[float] = mapped_column(Float, nullable=False)
    model_version: Mapped[str] = mapped_column(String(80), nullable=False)
    evidence_snapshot: Mapped[dict] = mapped_column(JSON, nullable=False)
    forecast_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    lock_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    event_cutoff_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class ProbabilityOutcomeRow(Base):
    """One immutable, source-attributed, final binary outcome per forecast."""

    __tablename__ = "probability_outcomes"
    __table_args__ = (
        UniqueConstraint("forecast_id", name="uq_probability_outcome_once"),
        UniqueConstraint("actual_source", "source_record_id", name="uq_probability_source_record"),
        Index("ix_probability_outcome_source", "actual_source", "retrieved_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    forecast_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("probability_forecasts.id", ondelete="RESTRICT"), nullable=False
    )
    actual_outcome: Mapped[bool] = mapped_column(nullable=False)
    actual_source: Mapped[str] = mapped_column(String(120), nullable=False)
    source_record_id: Mapped[str] = mapped_column(String(200), nullable=False)
    finality_policy: Mapped[str] = mapped_column(String(80), nullable=False)
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    scored_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
