"""Append-only sportsbook market observations."""
from datetime import UTC, datetime

from sqlalchemy import JSON, DateTime, Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class SportsbookMarketSnapshotRow(Base):
    __tablename__ = "sportsbook_market_snapshots"
    __table_args__ = (
        UniqueConstraint("provider", "source_record_id", name="uq_sportsbook_source_record"),
        Index("ix_sportsbook_game_phase", "game_id", "phase", "retrieved_at"),
        Index("ix_sportsbook_kickoff", "kickoff_at", "game_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    game_id: Mapped[str] = mapped_column(String(160), nullable=False)
    season: Mapped[int | None] = mapped_column()
    week: Mapped[int | None] = mapped_column()
    home_team: Mapped[str] = mapped_column(String(3), nullable=False)
    away_team: Mapped[str] = mapped_column(String(3), nullable=False)
    provider: Mapped[str] = mapped_column(String(80), nullable=False)
    sportsbook: Mapped[str] = mapped_column(String(120), nullable=False)
    source_record_id: Mapped[str] = mapped_column(String(200), nullable=False)
    phase: Mapped[str] = mapped_column(String(12), nullable=False)
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    kickoff_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    snapshot_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    snapshot: Mapped[dict] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC), nullable=False
    )
