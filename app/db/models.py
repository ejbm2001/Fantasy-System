"""Core evidence-store tables used by provider ingestion."""
from __future__ import annotations
from datetime import datetime, UTC
from uuid import uuid4
from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, JSON, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base


def new_id() -> str:
    return str(uuid4())


class SourceRegistryRow(Base):
    __tablename__ = "source_registry"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    provider_key: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    display_name: Mapped[str] = mapped_column(String(160))
    source_type: Mapped[str] = mapped_column(String(80))
    supported_categories: Mapped[list] = mapped_column(JSON, default=list)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    authority_notes: Mapped[str | None] = mapped_column(Text, nullable=True)


class NFLPlayerRow(Base):
    __tablename__ = "nfl_players"
    canonical_player_id: Mapped[str] = mapped_column(String(160), primary_key=True)
    full_name: Mapped[str] = mapped_column(String(200), index=True)
    position: Mapped[str] = mapped_column(String(12), index=True)
    current_team: Mapped[str | None] = mapped_column(String(8), nullable=True)
    roster_status: Mapped[str] = mapped_column(String(40), default="unknown")
    source_provider: Mapped[str] = mapped_column(String(80))
    source_record_id: Mapped[str] = mapped_column(String(160))
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class PlayerCrosswalkRow(Base):
    __tablename__ = "player_crosswalks"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    provider: Mapped[str] = mapped_column(String(80))
    provider_player_id: Mapped[str] = mapped_column(String(160))
    canonical_player_id: Mapped[str] = mapped_column(ForeignKey("nfl_players.canonical_player_id"))
    __table_args__ = (UniqueConstraint("provider", "provider_player_id"),)


class EvidenceRow(Base):
    __tablename__ = "evidence"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    entity_id: Mapped[str] = mapped_column(String(160), index=True)
    category: Mapped[str] = mapped_column(String(80), index=True)
    value: Mapped[str] = mapped_column(Text)
    provider: Mapped[str] = mapped_column(String(80))
    state: Mapped[str] = mapped_column(String(40))
    source_url: Mapped[str] = mapped_column(Text)
    source_record_id: Mapped[str] = mapped_column(String(200))
    payload_sha256: Mapped[str] = mapped_column(String(64))
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    __table_args__ = (UniqueConstraint("entity_id", "category", "provider", "source_record_id"),)


class ConflictRow(Base):
    __tablename__ = "evidence_conflicts"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    entity_id: Mapped[str] = mapped_column(String(160))
    category: Mapped[str] = mapped_column(String(80))
    values: Mapped[list] = mapped_column(JSON)
    providers: Mapped[list] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC))


class LeagueProfileRow(Base):
    __tablename__ = "league_profiles"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    owner_id: Mapped[str] = mapped_column(String(160), index=True)
    provider: Mapped[str] = mapped_column(String(40), index=True)
    provider_user_id: Mapped[str | None] = mapped_column(String(160), nullable=True)
    provider_league_id: Mapped[str] = mapped_column(String(160))
    provider_team_id: Mapped[str | None] = mapped_column(String(160), nullable=True)
    season: Mapped[int] = mapped_column(Integer)
    configuration: Mapped[dict] = mapped_column(JSON, default=dict)
    configuration_hash: Mapped[str] = mapped_column(String(64))
    verification_state: Mapped[str] = mapped_column(String(40), default="partial")
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    __table_args__ = (
        UniqueConstraint("owner_id", "provider", "provider_league_id", "season"),
    )


class OAuthTokenRow(Base):
    """Encrypted provider credentials bound to one authenticated D.N.A. tenant."""
    __tablename__ = "oauth_tokens"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    owner_id: Mapped[str] = mapped_column(String(160), index=True)
    provider: Mapped[str] = mapped_column(String(40))
    provider_user_id: Mapped[str] = mapped_column(String(160))
    access_token_ciphertext: Mapped[str] = mapped_column(Text)
    refresh_token_ciphertext: Mapped[str | None] = mapped_column(Text, nullable=True)
    token_type: Mapped[str] = mapped_column(String(40), default="Bearer")
    scopes: Mapped[list] = mapped_column(JSON, default=list)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC))
    __table_args__ = (
        UniqueConstraint("owner_id", "provider", "provider_user_id", name="uq_oauth_tenant_provider_user"),
    )


class OAuthStateRow(Base):
    """One-time, hashed OAuth state capability; raw state is never persisted."""
    __tablename__ = "oauth_states"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    state_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    owner_id: Mapped[str] = mapped_column(String(160), index=True)
    provider: Mapped[str] = mapped_column(String(40))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC))


class YahooRosterPlayerRow(Base):
    """Latest verified player-to-team roster membership for a Yahoo league."""
    __tablename__ = "yahoo_roster_players"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    owner_id: Mapped[str] = mapped_column(String(160), index=True)
    league_id: Mapped[str] = mapped_column(String(160), index=True)
    team_id: Mapped[str] = mapped_column(String(160), index=True)
    season: Mapped[int] = mapped_column(Integer, index=True)
    canonical_player_id: Mapped[str] = mapped_column(ForeignKey("nfl_players.canonical_player_id"), index=True)
    eligible_positions: Mapped[list] = mapped_column(JSON, default=list)
    selected_position: Mapped[str | None] = mapped_column(String(20), nullable=True)
    verification_state: Mapped[str] = mapped_column(String(40), default="partial")
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    __table_args__ = (
        UniqueConstraint("owner_id", "league_id", "team_id", "season", "canonical_player_id",
                         name="uq_yahoo_roster_membership"),
    )


class LeagueTruthReconciliationRow(Base):
    """Immutable audit of each attempt to reconcile authoritative league facts."""
    __tablename__ = "league_truth_reconciliations"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    owner_id: Mapped[str] = mapped_column(String(160), index=True)
    provider: Mapped[str] = mapped_column(String(40))
    league_id: Mapped[str] = mapped_column(String(160), index=True)
    team_id: Mapped[str] = mapped_column(String(160))
    season: Mapped[int] = mapped_column(Integer, index=True)
    status: Mapped[str] = mapped_column(String(20))
    verified_fields: Mapped[list] = mapped_column(JSON, default=list)
    missing_fields: Mapped[list] = mapped_column(JSON, default=list)
    blocked_reasons: Mapped[list] = mapped_column(JSON, default=list)
    provenance: Mapped[list] = mapped_column(JSON, default=list)
    reconciliation_digest: Mapped[str] = mapped_column(String(64))
    reconciled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
