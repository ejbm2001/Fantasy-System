"""Provider-neutral contract for normalized NFL projection adapters.

Vendor adapters should translate their raw payloads into these models before the
existing evidence-ingestion service is called. This module performs validation only;
it does not fetch data, assert vendor authority, or enable a source.
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from typing import Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class NFLProviderCapabilities(BaseModel):
    """Declared adapter coverage; declarations must be verified against real payloads."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    provider_key: str = Field(min_length=1, max_length=80)
    supports_projections: bool = False
    supports_schedule: bool = False
    supports_injuries: bool = False
    supports_transactions: bool = False
    supports_results: bool = False
    supports_final_status: bool = False
    supports_corrections: bool = False


class NormalizedNFLProjection(BaseModel):
    """A single player projection with sufficient scope and provenance to audit."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    canonical_player_id: str = Field(min_length=1, max_length=160)
    provider_record_id: str = Field(min_length=1, max_length=160)
    season: int = Field(ge=2000, le=2100)
    season_type: str
    week: int = Field(ge=1, le=22)
    scoring_format: str
    projected_points: Decimal = Field(ge=0)
    published_at: datetime
    retrieved_at: datetime
    kickoff_at: datetime | None = None
    provider_version: str | None = Field(default=None, max_length=120)

    @field_validator("season_type")
    @classmethod
    def validate_season_type(cls, value: str) -> str:
        value = value.strip().upper()
        if value not in {"REG", "POST"}:
            raise ValueError("season_type must be REG or POST")
        return value

    @field_validator("scoring_format")
    @classmethod
    def validate_scoring_format(cls, value: str) -> str:
        value = value.strip().lower()
        if value not in {"ppr", "half_ppr", "non_ppr", "custom"}:
            raise ValueError("unsupported scoring_format")
        return value

    @field_validator("published_at", "retrieved_at", "kickoff_at")
    @classmethod
    def require_aware_datetimes(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("provider timestamps must include a timezone")
        return value.astimezone(UTC)

    @field_validator("projected_points")
    @classmethod
    def require_finite_points(cls, value: Decimal) -> Decimal:
        if not value.is_finite():
            raise ValueError("projected_points must be finite")
        return value

    @model_validator(mode="after")
    def validate_record_scope(self) -> NormalizedNFLProjection:
        prefix = f"projection:{self.season}{self.season_type}:{self.week}:"
        if not self.provider_record_id.startswith(prefix):
            raise ValueError("provider_record_id must encode matching season and week")
        if self.published_at > self.retrieved_at:
            raise ValueError("published_at cannot be later than retrieved_at")
        return self


class NormalizedNFLGame(BaseModel):
    """Schedule/result record; finality must be explicit, never inferred from scores."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    provider_game_id: str = Field(min_length=1, max_length=160)
    season: int = Field(ge=2000, le=2100)
    season_type: str
    week: int = Field(ge=1, le=22)
    home_team: str = Field(min_length=2, max_length=3)
    away_team: str = Field(min_length=2, max_length=3)
    kickoff_at: datetime
    status: str
    home_score: int | None = Field(default=None, ge=0)
    away_score: int | None = Field(default=None, ge=0)
    finality_verified_at: datetime | None = None
    correction_window_closed: bool = False

    @field_validator("kickoff_at", "finality_verified_at")
    @classmethod
    def normalize_timestamp(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("game timestamps must include a timezone")
        return value.astimezone(UTC)

    @field_validator("season_type")
    @classmethod
    def validate_type(cls, value: str) -> str:
        value = value.strip().upper()
        if value not in {"REG", "POST"}:
            raise ValueError("season_type must be REG or POST")
        return value

    @field_validator("home_team", "away_team")
    @classmethod
    def normalize_team(cls, value: str) -> str:
        return value.strip().upper()

    @field_validator("status")
    @classmethod
    def validate_status(cls, value: str) -> str:
        value = value.strip().lower()
        if value not in {"scheduled", "in_progress", "final", "postponed", "cancelled"}:
            raise ValueError("unsupported game status")
        return value

    @model_validator(mode="after")
    def validate_finality(self) -> NormalizedNFLGame:
        if self.home_team == self.away_team:
            raise ValueError("home_team and away_team must differ")
        if self.status == "final" and (
            self.home_score is None
            or self.away_score is None
            or self.finality_verified_at is None
        ):
            raise ValueError("final game requires scores and explicit finality verification")
        if self.status != "final" and self.finality_verified_at is not None:
            raise ValueError("non-final game cannot carry finality_verified_at")
        return self


class NormalizedNFLAvailability(BaseModel):
    """Player availability/injury snapshot with explicit source timestamps."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    canonical_player_id: str = Field(min_length=1, max_length=160)
    provider_record_id: str = Field(min_length=1, max_length=160)
    status: str
    injury_type: str | None = Field(default=None, max_length=80)
    body_part: str | None = Field(default=None, max_length=80)
    practice_status: str | None = None
    published_at: datetime
    retrieved_at: datetime
    expected_return_at: datetime | None = None

    @field_validator("status")
    @classmethod
    def validate_status(cls, value: str) -> str:
        value = value.strip().lower()
        allowed = {
            "active", "inactive", "out", "doubtful", "questionable",
            "probable", "limited", "full", "injured_reserve", "unknown",
        }
        if value not in allowed:
            raise ValueError("unsupported player availability status")
        return value

    @field_validator("practice_status")
    @classmethod
    def validate_practice_status(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip().upper()
        if value not in {"DNP", "LIMITED", "FULL", "UNKNOWN"}:
            raise ValueError("practice_status must be DNP, LIMITED, FULL, or UNKNOWN")
        return value

    @field_validator("published_at", "retrieved_at", "expected_return_at")
    @classmethod
    def normalize_availability_timestamps(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("availability timestamps must include a timezone")
        return value.astimezone(UTC)

    @model_validator(mode="after")
    def validate_availability_provenance(self) -> NormalizedNFLAvailability:
        if self.published_at > self.retrieved_at:
            raise ValueError("published_at cannot be later than retrieved_at")
        return self


class NormalizedNFLTransaction(BaseModel):
    """Player transaction event; non-completed reports remain explicitly non-final."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    canonical_player_id: str = Field(min_length=1, max_length=160)
    provider_record_id: str = Field(min_length=1, max_length=160)
    transaction_type: str
    state: str
    team_from: str | None = Field(default=None, max_length=3)
    team_to: str | None = Field(default=None, max_length=3)
    occurred_at: datetime
    published_at: datetime
    retrieved_at: datetime

    @field_validator("transaction_type")
    @classmethod
    def validate_transaction_type(cls, value: str) -> str:
        value = value.strip().lower()
        if value not in {"signed", "released", "waived", "promoted", "elevated", "demoted", "traded"}:
            raise ValueError("unsupported transaction_type")
        return value

    @field_validator("state")
    @classmethod
    def validate_transaction_state(cls, value: str) -> str:
        value = value.strip().lower()
        if value not in {"completed", "reported", "rumored", "voided", "unknown"}:
            raise ValueError("unsupported transaction state")
        return value

    @field_validator("team_from", "team_to")
    @classmethod
    def validate_transaction_team(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip().upper()
        valid = {
            "ARI", "ATL", "BAL", "BUF", "CAR", "CHI", "CIN", "CLE", "DAL",
            "DEN", "DET", "GB", "HOU", "IND", "JAX", "KC", "LAC", "LAR",
            "LV", "MIA", "MIN", "NE", "NO", "NYG", "NYJ", "PHI", "PIT",
            "SEA", "SF", "TB", "TEN", "WAS",
        }
        if value not in valid:
            raise ValueError("transaction team must be a recognized NFL team code")
        return value

    @field_validator("occurred_at", "published_at", "retrieved_at")
    @classmethod
    def normalize_transaction_timestamps(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("transaction timestamps must include a timezone")
        return value.astimezone(UTC)

    @model_validator(mode="after")
    def validate_transaction_provenance(self) -> NormalizedNFLTransaction:
        if self.published_at > self.retrieved_at:
            raise ValueError("published_at cannot be later than retrieved_at")
        if self.occurred_at > self.retrieved_at:
            raise ValueError("occurred_at cannot be later than retrieved_at")
        if self.team_from is None and self.team_to is None:
            raise ValueError("transaction must identify at least one team")
        if self.transaction_type == "traded" and (
            self.team_from is None or self.team_to is None or self.team_from == self.team_to
        ):
            raise ValueError("trade must identify two different teams")
        return self



@runtime_checkable
class NFLProviderAdapter(Protocol):
    """Structural contract implemented by vendor-specific read-only adapters."""

    @property
    def capabilities(self) -> NFLProviderCapabilities: ...

    def fetch_projections(
        self, *, season: int, season_type: str, week: int, scoring_format: str
    ) -> list[NormalizedNFLProjection]: ...

    def fetch_schedule(
        self, *, season: int, season_type: str, week: int
    ) -> list[NormalizedNFLGame]: ...
