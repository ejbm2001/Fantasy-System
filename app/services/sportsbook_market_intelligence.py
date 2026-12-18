"""Source-attributed sportsbook market intelligence for D.N.A.

This module normalizes snapshots and exposes market movement, betting splits,
reverse-line-movement flags and evidence coverage. It does not produce wagers,
win probabilities or calibrated prediction adjustments.
"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from hashlib import sha256
import json
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.sportsbook import SportsbookMarketSnapshotRow

MarketPhase = Literal["opening", "current", "closing"]
MARKET_MAX_AGE = timedelta(hours=6)
PERCENTAGE_TOLERANCE = 1.5
DIVERGENCE_THRESHOLD = 10.0


class SportsbookMarketObservation(BaseModel):
    """One sportsbook's sourced line and optional betting-volume observation."""

    model_config = ConfigDict(extra="forbid")

    game_id: str = Field(min_length=1, max_length=160)
    season: int | None = Field(default=None, ge=2000, le=2100)
    week: int | None = Field(default=None, ge=1, le=22)
    home_team: str = Field(min_length=2, max_length=3)
    away_team: str = Field(min_length=2, max_length=3)
    provider: str = Field(min_length=1, max_length=80)
    sportsbook: str = Field(min_length=1, max_length=120)
    source_record_id: str = Field(min_length=1, max_length=200)
    source_url: str | None = Field(default=None, max_length=500)
    retrieved_at: datetime
    kickoff_at: datetime
    phase: MarketPhase
    game_total_points: float | None = Field(default=None, gt=0, le=100)
    home_spread: float | None = Field(default=None, ge=-50, le=50)
    over_odds_american: int | None = Field(default=None, ge=-10000, le=10000)
    under_odds_american: int | None = Field(default=None, ge=-10000, le=10000)
    home_spread_odds_american: int | None = Field(default=None, ge=-10000, le=10000)
    away_spread_odds_american: int | None = Field(default=None, ge=-10000, le=10000)
    over_handle_pct: float | None = Field(default=None, ge=0, le=100)
    under_handle_pct: float | None = Field(default=None, ge=0, le=100)
    over_ticket_pct: float | None = Field(default=None, ge=0, le=100)
    under_ticket_pct: float | None = Field(default=None, ge=0, le=100)
    home_spread_handle_pct: float | None = Field(default=None, ge=0, le=100)
    away_spread_handle_pct: float | None = Field(default=None, ge=0, le=100)
    home_spread_ticket_pct: float | None = Field(default=None, ge=0, le=100)
    away_spread_ticket_pct: float | None = Field(default=None, ge=0, le=100)
    # Legacy game-level amount; never assume it belongs to a specific market.
    total_handle_usd: float | None = Field(default=None, ge=0)
    handle_amount_basis: Literal["reported", "estimated"] | None = None
    handle_estimate_method: str | None = Field(default=None, max_length=300)
    over_under_market_handle_usd: float | None = Field(default=None, ge=0)
    over_under_handle_basis: Literal["reported", "estimated"] | None = None
    over_under_handle_estimate_method: str | None = Field(default=None, max_length=300)
    spread_market_handle_usd: float | None = Field(default=None, ge=0)
    spread_handle_basis: Literal["reported", "estimated"] | None = None
    spread_handle_estimate_method: str | None = Field(default=None, max_length=300)
    ticket_count: int | None = Field(default=None, ge=0)
    confidence: float = Field(ge=0, le=1)

    @field_validator("home_team", "away_team")
    @classmethod
    def normalize_team(cls, value: str) -> str:
        return value.strip().upper()

    @field_validator("provider", "sportsbook", "source_record_id")
    @classmethod
    def strip_identifiers(cls, value: str) -> str:
        return value.strip()

    @field_validator("retrieved_at", "kickoff_at")
    @classmethod
    def require_aware_timestamps(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("market timestamps must include a timezone")
        return value.astimezone(UTC)

    @field_validator(
        "game_total_points",
        "home_spread",
        "over_handle_pct",
        "under_handle_pct",
        "over_ticket_pct",
        "under_ticket_pct",
        "home_spread_handle_pct",
        "away_spread_handle_pct",
        "home_spread_ticket_pct",
        "away_spread_ticket_pct",
        "total_handle_usd",
        "over_under_market_handle_usd",
        "spread_market_handle_usd",
        "confidence",
    )
    @classmethod
    def require_finite_values(cls, value: float | None) -> float | None:
        if value is not None and (value != value or value in {float("inf"), float("-inf")}):
            raise ValueError("market values must be finite")
        return value

    @model_validator(mode="after")
    def validate_market_record(self):
        if self.home_team == self.away_team:
            raise ValueError("home and away teams must be different")
        percentage_pairs = (
            ("over_handle_pct", "under_handle_pct"),
            ("over_ticket_pct", "under_ticket_pct"),
            ("home_spread_handle_pct", "away_spread_handle_pct"),
            ("home_spread_ticket_pct", "away_spread_ticket_pct"),
        )
        for left_name, right_name in percentage_pairs:
            left, right = getattr(self, left_name), getattr(self, right_name)
            if (left is None) != (right is None):
                raise ValueError(f"{left_name} and {right_name} must be supplied together")
            if left is not None and abs(left + right - 100.0) > PERCENTAGE_TOLERANCE:
                raise ValueError(f"{left_name} and {right_name} must sum to 100%")
        if self.total_handle_usd is None and self.handle_amount_basis is not None:
            raise ValueError("handle amount basis requires a reported or estimated dollar amount")
        if self.total_handle_usd is not None and self.handle_amount_basis is None:
            raise ValueError("dollar handle must be labeled reported or estimated")
        if self.handle_amount_basis == "estimated" and not self.handle_estimate_method:
            raise ValueError("estimated dollar handle requires its estimation method")
        if self.handle_amount_basis == "reported" and self.handle_estimate_method:
            raise ValueError("reported dollar handle must not include an estimate method")
        for amount, basis, method, label in (
            (self.over_under_market_handle_usd, self.over_under_handle_basis,
             self.over_under_handle_estimate_method, "over/under"),
            (self.spread_market_handle_usd, self.spread_handle_basis,
             self.spread_handle_estimate_method, "spread"),
        ):
            if amount is None and (basis is not None or method is not None):
                raise ValueError(f"{label} handle basis/method requires a market handle amount")
            if amount is not None and basis is None:
                raise ValueError(f"{label} market handle amount must be labeled reported or estimated")
            if basis == "estimated" and not method:
                raise ValueError(f"estimated {label} market handle requires its estimation method")
            if basis == "reported" and method:
                raise ValueError(f"reported {label} market handle must not include an estimate method")
        if self.phase == "current" and (
            self.game_total_points is None or self.home_spread is None
        ):
            raise ValueError("current market observation requires both total and home spread")
        for odds in (
            self.over_odds_american,
            self.under_odds_american,
            self.home_spread_odds_american,
            self.away_spread_odds_american,
        ):
            if odds == 0:
                raise ValueError("American odds cannot be zero")
        return self


def _is_fresh(observation: SportsbookMarketObservation, now: datetime) -> bool:
    age = now - observation.retrieved_at
    return timedelta(0) <= age <= MARKET_MAX_AGE


def _underdog(home_spread: float) -> tuple[str, float]:
    if home_spread < 0:
        return "away", abs(home_spread)
    if home_spread > 0:
        return "home", abs(home_spread)
    return "pick_em", 0.0


def _movement_signals(
    opening: SportsbookMarketObservation | None,
    current: SportsbookMarketObservation,
) -> list[str]:
    signals: list[str] = []
    if opening is not None and opening.game_total_points is not None and current.game_total_points is not None:
        delta = current.game_total_points - opening.game_total_points
        if delta > 0:
            signals.append("total_moved_toward_over")
        elif delta < 0:
            signals.append("total_moved_toward_under")
        if current.over_ticket_pct is not None and current.under_ticket_pct is not None:
            if current.over_ticket_pct > 50 and delta < 0:
                signals.append("reverse_line_movement_against_over_ticket_majority")
            elif current.under_ticket_pct > 50 and delta > 0:
                signals.append("reverse_line_movement_against_under_ticket_majority")
        if current.over_handle_pct is not None and current.under_handle_pct is not None:
            if current.over_handle_pct > 50 and delta < 0:
                signals.append("reverse_line_movement_against_over_handle_majority")
            elif current.under_handle_pct > 50 and delta > 0:
                signals.append("reverse_line_movement_against_under_handle_majority")
    if opening is not None and opening.home_spread is not None and current.home_spread is not None:
        delta = current.home_spread - opening.home_spread
        if delta > 0:
            signals.append("spread_moved_toward_away_team")
        elif delta < 0:
            signals.append("spread_moved_toward_home_team")
        if current.home_spread_ticket_pct is not None:
            if current.home_spread_ticket_pct > 50 and delta > 0:
                signals.append("reverse_line_movement_against_home_ticket_majority")
            elif current.away_spread_ticket_pct > 50 and delta < 0:
                signals.append("reverse_line_movement_against_away_ticket_majority")
        if current.home_spread_handle_pct is not None:
            if current.home_spread_handle_pct > 50 and delta > 0:
                signals.append("reverse_line_movement_against_home_handle_majority")
            elif current.away_spread_handle_pct > 50 and delta < 0:
                signals.append("reverse_line_movement_against_away_handle_majority")
    if (
        current.over_handle_pct is not None
        and current.over_ticket_pct is not None
        and abs(current.over_handle_pct - current.over_ticket_pct) >= DIVERGENCE_THRESHOLD
    ):
        signals.append("over_handle_ticket_divergence")
    if (
        current.under_handle_pct is not None
        and current.under_ticket_pct is not None
        and abs(current.under_handle_pct - current.under_ticket_pct) >= DIVERGENCE_THRESHOLD
    ):
        signals.append("under_handle_ticket_divergence")
    if (
        current.home_spread_handle_pct is not None
        and current.home_spread_ticket_pct is not None
        and abs(current.home_spread_handle_pct - current.home_spread_ticket_pct)
        >= DIVERGENCE_THRESHOLD
    ):
        signals.append("home_spread_handle_ticket_divergence")
    if (
        current.away_spread_handle_pct is not None
        and current.away_spread_ticket_pct is not None
        and abs(current.away_spread_handle_pct - current.away_spread_ticket_pct)
        >= DIVERGENCE_THRESHOLD
    ):
        signals.append("away_spread_handle_ticket_divergence")
    return signals


def evaluate_sportsbook_market_intelligence(
    observations: list[SportsbookMarketObservation | dict],
    *,
    now: datetime | None = None,
    dna_home_margin: float | None = None,
    dna_game_total: float | None = None,
) -> dict:
    """Summarize one game's market evidence without converting it into a win probability."""
    checked_at = now or datetime.now(UTC)
    if checked_at.tzinfo is None or checked_at.utcoffset() is None:
        raise ValueError("now must include a timezone")
    checked_at = checked_at.astimezone(UTC)
    records = [SportsbookMarketObservation.model_validate(item) for item in observations]
    if not records:
        return {
            "status": "unavailable",
            "market_intelligence_score": 0,
            "score_definition": "Evidence coverage only; not a win probability or confidence.",
            "blockers": ["no sportsbook observations supplied"],
        }
    first = records[0]
    for item in records:
        if (
            item.game_id != first.game_id
            or item.home_team != first.home_team
            or item.away_team != first.away_team
            or item.kickoff_at != first.kickoff_at
        ):
            raise ValueError("all sportsbook observations must describe the exact same game")
        if checked_at >= item.kickoff_at:
            raise ValueError("market intelligence must be evaluated before kickoff")
        if item.retrieved_at > checked_at:
            raise ValueError("market observations cannot be future-dated")
    keys = [(item.sportsbook.casefold(), item.phase) for item in records]
    if len(keys) != len(set(keys)):
        raise ValueError("duplicate sportsbook and market phase observations")

    current = [item for item in records if item.phase == "current"]
    if not current:
        return {
            "status": "unavailable",
            "game_id": first.game_id,
            "market_intelligence_score": 0,
            "score_definition": "Evidence coverage only; not a win probability or confidence.",
            "blockers": ["at least one current sportsbook line is required"],
        }
    fresh_current = [item for item in current if _is_fresh(item, checked_at)]
    if len(fresh_current) != len(current):
        raise ValueError("one or more current sportsbook observations are stale or future-dated")

    opening_by_book = {
        item.sportsbook.casefold(): item for item in records if item.phase == "opening"
    }
    closing_by_book = {
        item.sportsbook.casefold(): item for item in records if item.phase == "closing"
    }
    book_details = []
    all_signals: list[str] = []
    for item in current:
        opening = opening_by_book.get(item.sportsbook.casefold())
        closing = closing_by_book.get(item.sportsbook.casefold())
        signals = _movement_signals(opening, item)
        all_signals.extend(signals)
        book_details.append(
            {
                "sportsbook": item.sportsbook,
                "provider": item.provider,
                "source_record_id": item.source_record_id,
                "source_url": item.source_url,
                "retrieved_at": item.retrieved_at.isoformat(),
                "confidence": item.confidence,
                "game_total_points": item.game_total_points,
                "home_spread": item.home_spread,
                "underdog": (
                    {
                        "team": first.away_team if _underdog(item.home_spread)[0] == "away"
                        else first.home_team if _underdog(item.home_spread)[0] == "home"
                        else None,
                        "points_received": _underdog(item.home_spread)[1],
                    }
                ),
                "opening_total_points": opening.game_total_points if opening else None,
                "current_total_movement": (
                    item.game_total_points - opening.game_total_points
                    if opening and opening.game_total_points is not None
                    and item.game_total_points is not None else None
                ),
                "closing_total_points": closing.game_total_points if closing else None,
                "closing_total_movement_from_opening": (
                    closing.game_total_points - opening.game_total_points
                    if closing and opening and closing.game_total_points is not None
                    and opening.game_total_points is not None else None
                ),
                "opening_home_spread": opening.home_spread if opening else None,
                "current_home_spread_movement": (
                    item.home_spread - opening.home_spread
                    if opening and opening.home_spread is not None
                    and item.home_spread is not None else None
                ),
                "closing_home_spread": closing.home_spread if closing else None,
                "closing_home_spread_movement_from_opening": (
                    closing.home_spread - opening.home_spread
                    if closing and opening and closing.home_spread is not None
                    and opening.home_spread is not None else None
                ),
                "betting_splits": {
                    "over_handle_pct": item.over_handle_pct,
                    "under_handle_pct": item.under_handle_pct,
                    "over_ticket_pct": item.over_ticket_pct,
                    "under_ticket_pct": item.under_ticket_pct,
                    "home_spread_handle_pct": item.home_spread_handle_pct,
                    "away_spread_handle_pct": item.away_spread_handle_pct,
                    "home_spread_ticket_pct": item.home_spread_ticket_pct,
                    "away_spread_ticket_pct": item.away_spread_ticket_pct,
                    "total_handle_usd": item.total_handle_usd,
                    "handle_amount_basis": item.handle_amount_basis,
                    "handle_estimate_method": item.handle_estimate_method,
                    "over_under_market_handle_usd": item.over_under_market_handle_usd,
                    "over_under_handle_basis": item.over_under_handle_basis,
                    "over_under_handle_estimate_method": item.over_under_handle_estimate_method,
                    "spread_market_handle_usd": item.spread_market_handle_usd,
                    "spread_handle_basis": item.spread_handle_basis,
                    "spread_handle_estimate_method": item.spread_handle_estimate_method,
                    "derived_side_handle_usd": {
                        "over": round(item.over_under_market_handle_usd * item.over_handle_pct / 100, 2)
                        if item.over_under_market_handle_usd is not None and item.over_handle_pct is not None else None,
                        "under": round(item.over_under_market_handle_usd * item.under_handle_pct / 100, 2)
                        if item.over_under_market_handle_usd is not None and item.under_handle_pct is not None else None,
                        "home_spread": round(item.spread_market_handle_usd * item.home_spread_handle_pct / 100, 2)
                        if item.spread_market_handle_usd is not None and item.home_spread_handle_pct is not None else None,
                        "away_spread": round(item.spread_market_handle_usd * item.away_spread_handle_pct / 100, 2)
                        if item.spread_market_handle_usd is not None and item.away_spread_handle_pct is not None else None,
                        "basis": "derived_estimate_from_market_handle_times_reported_or_estimated_handle_percentage",
                    },
                    "ticket_count": item.ticket_count,
                },
                "signals": signals,
            }
        )

    mean_total = sum(item.game_total_points for item in fresh_current) / len(fresh_current)
    mean_home_spread = sum(item.home_spread for item in fresh_current) / len(fresh_current)
    underdog_side, underdog_points = _underdog(mean_home_spread)
    home_implied = mean_total / 2 - mean_home_spread / 2
    away_implied = mean_total / 2 + mean_home_spread / 2

    has_opening = any(item.phase == "opening" for item in records)
    has_closing = any(item.phase == "closing" for item in records)
    has_total_splits = any(
        item.over_handle_pct is not None and item.over_ticket_pct is not None for item in current
    )
    has_spread_splits = any(
        item.home_spread_handle_pct is not None and item.home_spread_ticket_pct is not None
        for item in current
    )
    has_reported_handle = any(
        item.total_handle_usd is not None and item.handle_amount_basis == "reported"
        for item in current
    )
    coverage = {
        "current_lines": True,
        "opening_lines": has_opening,
        "closing_lines": has_closing,
        "over_under_handle_and_ticket_splits": has_total_splits,
        "favorite_underdog_handle_and_ticket_splits": has_spread_splits,
        "reported_total_dollars_wagered": has_reported_handle,
        "multiple_sportsbooks": len({item.sportsbook.casefold() for item in current}) >= 2,
        "fresh_current_observations": len(fresh_current) == len(current),
    }
    score = round(100 * sum(coverage.values()) / len(coverage))
    dna_alignment = None
    if dna_home_margin is not None or dna_game_total is not None:
        dna_alignment = {
            "status": "comparison_available",
            "dna_home_margin": dna_home_margin,
            "market_implied_home_margin": -mean_home_spread,
            "home_margin_difference_dna_minus_market": (
                dna_home_margin + mean_home_spread if dna_home_margin is not None else None
            ),
            "dna_game_total": dna_game_total,
            "market_consensus_game_total": mean_total,
            "game_total_difference_dna_minus_market": (
                dna_game_total - mean_total if dna_game_total is not None else None
            ),
            "note": "Raw differences only; no uncalibrated composite alignment score is assigned.",
        }
    return {
        "status": "available",
        "game_id": first.game_id,
        "home_team": first.home_team,
        "away_team": first.away_team,
        "kickoff_at": first.kickoff_at.isoformat(),
        "market_consensus": {
            "current_game_total_points": round(mean_total, 3),
            "current_home_spread": round(mean_home_spread, 3),
            "underdog": {
                "team": first.away_team if underdog_side == "away"
                else first.home_team if underdog_side == "home" else None,
                "points_received": round(underdog_points, 3),
            },
            "home_implied_team_total": round(home_implied, 3),
            "away_implied_team_total": round(away_implied, 3),
            "sportsbook_count": len(fresh_current),
        },
        "sportsbooks": book_details,
        "market_intelligence_score": score,
        "score_definition": (
            "Unweighted evidence-coverage score across eight disclosed data categories. "
            "It measures completeness, not market direction, prediction confidence or win probability."
        ),
        "coverage": coverage,
        "signals": sorted(set(all_signals)),
        "dna_market_comparison": dna_alignment,
        "limitations": [
            "Handle percentages and ticket percentages are distinct and are never substituted.",
            "Dollar handle is sportsbook/provider-specific; do not sum across books or providers.",
            "Estimated dollar handle must include its estimation method and remains labeled estimated.",
            "Missing betting data is unknown, never interpreted as zero.",
            "Reverse line movement is an investigation flag, not proof of sharp action or an outcome.",
            "Consensus lines are arithmetic means of fresh current observations; betting splits are not pooled.",
            "The score is uncalibrated evidence coverage, not a prediction, wager recommendation or confidence.",
            "No sportsbook data source or paid feed is activated by this analytics module.",
        ],
        "checked_at": checked_at.isoformat(),
    }


def persist_sportsbook_observation(
    session: Session,
    observation: SportsbookMarketObservation | dict,
) -> str:
    """Persist a normalized immutable observation; exact source retries are idempotent."""
    item = SportsbookMarketObservation.model_validate(observation)
    payload = item.model_dump(mode="json")
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    digest = sha256(canonical.encode("utf-8")).hexdigest()
    existing = session.scalar(
        select(SportsbookMarketSnapshotRow).where(
            SportsbookMarketSnapshotRow.provider == item.provider,
            SportsbookMarketSnapshotRow.source_record_id == item.source_record_id,
        )
    )
    if existing:
        if existing.snapshot_sha256 != digest:
            raise ValueError("provider source record was reused with different market content")
        return existing.id
    row = SportsbookMarketSnapshotRow(
        id=str(uuid4()),
        game_id=item.game_id,
        season=item.season,
        week=item.week,
        home_team=item.home_team,
        away_team=item.away_team,
        provider=item.provider,
        sportsbook=item.sportsbook,
        source_record_id=item.source_record_id,
        phase=item.phase,
        retrieved_at=item.retrieved_at,
        kickoff_at=item.kickoff_at,
        snapshot_sha256=digest,
        snapshot=payload,
    )
    session.add(row)
    session.flush()
    return row.id
