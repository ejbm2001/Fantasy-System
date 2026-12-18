from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import JSON, DateTime, ForeignKey, Index, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


def new_id() -> str:
    return str(uuid4())


class EvidenceRow(Base):
    __tablename__ = "evidence_records"
    __table_args__ = (
        Index("ix_evidence_entity_category", "entity_type", "entity_id", "category"),
        Index(
            "uq_evidence_provider_record_scope",
            "provider",
            "provider_record_id",
            "entity_type",
            "entity_id",
            "category",
            unique=True,
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    entity_type: Mapped[str] = mapped_column(String(40), nullable=False)
    entity_id: Mapped[str] = mapped_column(String(160), nullable=False)
    category: Mapped[str] = mapped_column(String(40), nullable=False)
    value: Mapped[str] = mapped_column(Text, nullable=False)
    provider: Mapped[str] = mapped_column(String(80), nullable=False)
    provider_record_id: Mapped[str] = mapped_column(String(160), nullable=False)
    state: Mapped[str] = mapped_column(String(20), nullable=False)
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    source_url: Mapped[str | None] = mapped_column(String(500))
    payload_sha256: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC), nullable=False
    )


class PlayerCrosswalkRow(Base):
    __tablename__ = "player_identity_crosswalk"
    __table_args__ = (
        UniqueConstraint("provider", "provider_player_id", name="uq_provider_player"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    provider: Mapped[str] = mapped_column(String(80), nullable=False)
    provider_player_id: Mapped[str] = mapped_column(String(160), nullable=False)
    canonical_player_id: Mapped[str] = mapped_column(String(160), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC), nullable=False
    )


class ConflictRow(Base):
    __tablename__ = "evidence_conflicts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    entity_type: Mapped[str] = mapped_column(String(40), nullable=False)
    entity_id: Mapped[str] = mapped_column(String(160), nullable=False)
    category: Mapped[str] = mapped_column(String(40), nullable=False)
    values: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    providers: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    detected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    resolution_note: Mapped[str | None] = mapped_column(Text)


class SourceRegistryRow(Base):
    __tablename__ = "source_registry"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    provider_key: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    display_name: Mapped[str] = mapped_column(String(160), nullable=False)
    source_type: Mapped[str] = mapped_column(String(40), nullable=False)
    supported_categories: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    authority_notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    enabled: Mapped[bool] = mapped_column(default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC), nullable=False
    )


class NFLPlayerRow(Base):
    __tablename__ = "nfl_players"

    canonical_player_id: Mapped[str] = mapped_column(String(160), primary_key=True)
    full_name: Mapped[str] = mapped_column(String(160), nullable=False)
    position: Mapped[str] = mapped_column(String(8), nullable=False)
    current_team: Mapped[str | None] = mapped_column(String(8))
    roster_status: Mapped[str] = mapped_column(String(32), nullable=False, default="unknown")
    source_provider: Mapped[str] = mapped_column(String(80), nullable=False)
    source_record_id: Mapped[str] = mapped_column(String(160), nullable=False)
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC),
        nullable=False,
    )


class LeagueProfileRow(Base):
    __tablename__ = "league_profiles"
    __table_args__ = (
        UniqueConstraint(
            "owner_id", "provider", "provider_league_id", "season", name="uq_owner_provider_league"
        ),
        Index("ix_league_owner_provider", "owner_id", "provider"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    owner_id: Mapped[str] = mapped_column(String(160), nullable=False)
    provider: Mapped[str] = mapped_column(String(40), nullable=False)
    provider_user_id: Mapped[str] = mapped_column(String(160), nullable=False)
    provider_league_id: Mapped[str] = mapped_column(String(160), nullable=False)
    provider_team_id: Mapped[str | None] = mapped_column(String(160))
    season: Mapped[int] = mapped_column(nullable=False)
    configuration: Mapped[dict] = mapped_column(JSON, nullable=False)
    configuration_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    verification_state: Mapped[str] = mapped_column(String(20), nullable=False, default="unknown")
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC),
        nullable=False,
    )


class LeagueRosterPlayerRow(Base):
    """Tenant- and league-scoped roster membership and provider-observed eligibility."""

    __tablename__ = "league_roster_players"
    __table_args__ = (
        UniqueConstraint(
            "owner_id",
            "provider",
            "provider_league_id",
            "season",
            "canonical_player_id",
            name="uq_league_roster_player",
        ),
        Index(
            "ix_league_roster_scope",
            "owner_id",
            "provider",
            "provider_league_id",
            "season",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    owner_id: Mapped[str] = mapped_column(String(160), nullable=False)
    provider: Mapped[str] = mapped_column(String(40), nullable=False)
    provider_user_id: Mapped[str] = mapped_column(String(160), nullable=False)
    provider_league_id: Mapped[str] = mapped_column(String(160), nullable=False)
    season: Mapped[int] = mapped_column(nullable=False)
    canonical_player_id: Mapped[str] = mapped_column(String(160), nullable=False)
    position: Mapped[str] = mapped_column(String(8), nullable=False)
    eligible_positions: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    verification_state: Mapped[str] = mapped_column(String(24), nullable=False)
    source_provider: Mapped[str] = mapped_column(String(80), nullable=False)
    source_record_id: Mapped[str] = mapped_column(String(160), nullable=False)
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class YahooTeamRosterSnapshotRow(Base):
    """Append-only provider snapshot identifying one Yahoo team's roster."""

    __tablename__ = "yahoo_team_roster_snapshots"
    __table_args__ = (
        Index(
            "ix_yahoo_team_roster_scope",
            "owner_id",
            "provider",
            "provider_league_id",
            "season",
            "provider_team_id",
            "retrieved_at",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    owner_id: Mapped[str] = mapped_column(String(160), nullable=False)
    provider: Mapped[str] = mapped_column(String(40), nullable=False)
    provider_user_id: Mapped[str] = mapped_column(String(160), nullable=False)
    provider_league_id: Mapped[str] = mapped_column(String(160), nullable=False)
    season: Mapped[int] = mapped_column(nullable=False)
    week: Mapped[int] = mapped_column(nullable=False, default=1)
    provider_team_id: Mapped[str] = mapped_column(String(160), nullable=False)
    provider_team_key: Mapped[str] = mapped_column(String(200), nullable=False)
    source_provider: Mapped[str] = mapped_column(String(80), nullable=False)
    source_record_id: Mapped[str] = mapped_column(String(200), nullable=False)
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    completeness_state: Mapped[str] = mapped_column(String(24), nullable=False)
    player_count: Mapped[int] = mapped_column(nullable=False)


class YahooTeamRosterPlayerRow(Base):
    """Player membership and provider-observed eligibility in one team snapshot."""

    __tablename__ = "yahoo_team_roster_snapshot_players"
    __table_args__ = (
        UniqueConstraint(
            "snapshot_id",
            "canonical_player_id",
            name="uq_yahoo_team_snapshot_player",
        ),
        Index("ix_yahoo_team_snapshot_player_identity", "canonical_player_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    snapshot_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("yahoo_team_roster_snapshots.id", ondelete="RESTRICT"),
        nullable=False,
    )
    provider_player_id: Mapped[str] = mapped_column(String(160), nullable=False)
    canonical_player_id: Mapped[str] = mapped_column(String(160), nullable=False)
    position: Mapped[str] = mapped_column(String(8), nullable=False)
    eligible_positions: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    eligibility_state: Mapped[str] = mapped_column(String(32), nullable=False)
    selected_position: Mapped[str | None] = mapped_column(String(16))
    lineup_slot_state: Mapped[str] = mapped_column(String(24), nullable=False, default="unknown")
    lock_state: Mapped[str] = mapped_column(String(24), nullable=False, default="unknown")


class OAuthStateRow(Base):
    """Single-use OAuth CSRF state; only a digest of the browser-visible value is stored."""

    __tablename__ = "oauth_states"
    __table_args__ = (Index("ix_oauth_state_owner_provider", "owner_id", "provider"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    state_sha256: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    owner_id: Mapped[str] = mapped_column(String(160), nullable=False)
    provider: Mapped[str] = mapped_column(String(40), nullable=False)
    redirect_uri: Mapped[str] = mapped_column(String(500), nullable=False)
    nonce_sha256: Mapped[str | None] = mapped_column(String(64))
    code_verifier_ciphertext: Mapped[str | None] = mapped_column(Text)
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class OAuthTokenRow(Base):
    """Tenant-bound OAuth credentials encrypted before persistence."""

    __tablename__ = "oauth_tokens"
    __table_args__ = (
        UniqueConstraint("owner_id", "provider", "provider_user_id", name="uq_oauth_token_tenant"),
        Index("ix_oauth_token_owner_provider", "owner_id", "provider"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    owner_id: Mapped[str] = mapped_column(String(160), nullable=False)
    provider: Mapped[str] = mapped_column(String(40), nullable=False)
    provider_user_id: Mapped[str] = mapped_column(String(160), nullable=False)
    access_token_ciphertext: Mapped[str] = mapped_column(Text, nullable=False)
    refresh_token_ciphertext: Mapped[str | None] = mapped_column(Text)
    token_type: Mapped[str] = mapped_column(String(40), nullable=False, default="Bearer")
    scopes: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC),
        nullable=False,
    )



class FlaimYahooLeagueSnapshotRow(Base):
    """Append-only, tenant-scoped Flaim-to-Yahoo league snapshot; never authenticated Yahoo truth."""

    __tablename__ = "flaim_yahoo_league_snapshots"
    __table_args__ = (
        Index(
            "ix_flaim_yahoo_snapshot_scope",
            "owner_id",
            "provider_league_id",
            "season",
            "retrieved_at",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    owner_id: Mapped[str] = mapped_column(String(160), nullable=False)
    provider: Mapped[str] = mapped_column(String(40), nullable=False)
    provider_league_id: Mapped[str] = mapped_column(String(160), nullable=False)
    provider_team_id: Mapped[str] = mapped_column(String(160), nullable=False)
    season: Mapped[int] = mapped_column(nullable=False)
    bridge_source: Mapped[str] = mapped_column(String(80), nullable=False)
    source_authority: Mapped[str] = mapped_column(String(100), nullable=False)
    verification_state: Mapped[str] = mapped_column(String(24), nullable=False)
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    snapshot_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    snapshot: Mapped[dict] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC), nullable=False
    )
