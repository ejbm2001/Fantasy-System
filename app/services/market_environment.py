"""Sportsbook game-total context for D.N.A. kicker and D/ST decisions.

Market lines are contextual evidence, not fantasy projections or guarantees. This
module never fetches odds and must receive a sourced, timestamped market snapshot.
Thresholds below are transparent heuristics and are not calibrated coefficients.
"""

from datetime import UTC, datetime, timedelta
from math import isfinite

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

MARKET_MAX_AGE = timedelta(hours=6)


class GameMarketEvidence(BaseModel):
    """One sportsbook's total, spread and derived implied team totals."""

    model_config = ConfigDict(extra="forbid")

    game_id: str = Field(min_length=1, max_length=160)
    home_team: str = Field(min_length=2, max_length=3)
    away_team: str = Field(min_length=2, max_length=3)
    sportsbook: str = Field(min_length=1, max_length=120)
    source_record_id: str = Field(min_length=1, max_length=160)
    retrieved_at: datetime
    kickoff_at: datetime
    game_total_points: float = Field(gt=0, le=100)
    home_spread: float = Field(ge=-40, le=40)
    home_implied_team_total: float = Field(ge=0, le=70)
    away_implied_team_total: float = Field(ge=0, le=70)
    confidence: float = Field(ge=0, le=1)

    @field_validator("home_team", "away_team")
    @classmethod
    def normalize_team(cls, value: str) -> str:
        return value.strip().upper()

    @field_validator("retrieved_at", "kickoff_at")
    @classmethod
    def require_aware_timestamp(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("market timestamps must include a timezone")
        return value.astimezone(UTC)

    @field_validator(
        "game_total_points",
        "home_spread",
        "home_implied_team_total",
        "away_implied_team_total",
        "confidence",
    )
    @classmethod
    def require_finite_market_values(cls, value: float) -> float:
        if not isfinite(value):
            raise ValueError("market values must be finite")
        return value

    @model_validator(mode="after")
    def validate_market_consistency(self):
        if self.home_team == self.away_team:
            raise ValueError("home and away teams must be different")
        if (
            abs(
                self.home_implied_team_total + self.away_implied_team_total - self.game_total_points
            )
            > 1.0
        ):
            raise ValueError("implied team totals must reconcile to the game total")
        if (
            abs(self.home_implied_team_total - self.away_implied_team_total + self.home_spread)
            > 2.0
        ):
            raise ValueError("implied team totals do not reconcile to the home spread")
        return self


def evaluate_game_market_context(
    evidence: GameMarketEvidence | dict,
    *,
    team: str,
    opponent_team: str,
    position_group: str,
    now: datetime | None = None,
) -> dict:
    """Translate sourced game lines into explainable kicker/DST context flags.

    position_group must be 'K' or 'DST'. The result is not a point projection,
    a start/sit decision, or a substitute for weather, injury, usage or matchup data.
    """
    market = GameMarketEvidence.model_validate(evidence)
    checked_at = now or datetime.now(UTC)
    if checked_at.tzinfo is None or checked_at.utcoffset() is None:
        raise ValueError("now must include a timezone")
    checked_at = checked_at.astimezone(UTC)
    if checked_at >= market.kickoff_at:
        raise ValueError("market context must be evaluated before kickoff")
    age = checked_at - market.retrieved_at
    if age < timedelta(0) or age > MARKET_MAX_AGE:
        raise ValueError("sportsbook market evidence is stale or future-dated")

    selected_team = team.strip().upper()
    selected_opponent = opponent_team.strip().upper()
    if {selected_team, selected_opponent} != {market.home_team, market.away_team}:
        raise ValueError("team and opponent must match the market's exact game")
    group = position_group.strip().upper()
    if group == "D/ST":
        group = "DST"
    if group not in {"K", "DST"}:
        raise ValueError("market context currently supports K and DST position groups")

    team_total = (
        market.home_implied_team_total
        if selected_team == market.home_team
        else market.away_implied_team_total
    )
    opponent_total = (
        market.away_implied_team_total
        if selected_opponent == market.away_team
        else market.home_implied_team_total
    )
    spread_from_team_view = (
        -market.home_spread if selected_team == market.home_team else market.home_spread
    )
    signals = []
    if market.game_total_points <= 40:
        signals.append("low_game_total")
    elif market.game_total_points >= 50:
        signals.append("high_game_total")
    if team_total <= 17.5:
        signals.append("low_own_team_implied_total")
    elif team_total >= 27:
        signals.append("high_own_team_implied_total")
    if opponent_total <= 17.5:
        signals.append("low_opponent_implied_total")
    elif opponent_total >= 27:
        signals.append("high_opponent_implied_total")
    if abs(spread_from_team_view) >= 7.5:
        signals.append("large_spread_game_script_uncertainty")

    if group == "K":
        interpretation = (
            "Higher implied team scoring generally supports field-goal and extra-point "
            "opportunity; a low implied total is a scoring-environment concern."
        )
        favorable = ["high_own_team_implied_total", "high_game_total"]
        unfavorable = ["low_own_team_implied_total", "low_game_total"]
    else:
        interpretation = (
            "A lower opponent implied total can support D/ST matchup outlook; a high "
            "opponent implied total is a scoring-risk signal. Pressure, turnovers and "
            "defensive personnel must still be evaluated independently."
        )
        favorable = ["low_opponent_implied_total", "low_game_total"]
        unfavorable = ["high_opponent_implied_total", "high_game_total"]

    return {
        "status": "context_available",
        "position_group": group,
        "game_id": market.game_id,
        "team": selected_team,
        "opponent_team": selected_opponent,
        "game_total_points": market.game_total_points,
        "team_implied_total_points": team_total,
        "opponent_implied_total_points": opponent_total,
        "home_spread": market.home_spread,
        "spread_from_team_view": spread_from_team_view,
        "sportsbook": market.sportsbook,
        "source_record_id": market.source_record_id,
        "retrieved_at": market.retrieved_at.isoformat(),
        "confidence": market.confidence,
        "signals": signals,
        "favorable_context": [item for item in favorable if item in signals],
        "unfavorable_context": [item for item in unfavorable if item in signals],
        "interpretation": interpretation,
        "limitations": [
            "Sportsbook lines are market context, not guaranteed outcomes or fantasy points.",
            "Implied team totals are derived from the supplied game total and spread.",
            "Thresholds are transparent heuristics and have not been calibrated.",
            (
                "For D/ST, this market context does not measure defensive pressure, sacks, "
                "turnover creation, opponent offensive line health, or defensive personnel."
            ),
            (
                "This context cannot override verified weather, injuries, usage, matchup "
                "or league rules."
            ),
        ],
    }
