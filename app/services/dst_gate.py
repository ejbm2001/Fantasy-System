"""Fail-closed evidence gate for fantasy D/ST candidates.

This validates sourced inputs before ranking. It deliberately does not invent
weights, projections, turnover probabilities, or a final start/sit recommendation.
"""
from datetime import UTC, datetime, timedelta
from math import isfinite

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.services.market_environment import GameMarketEvidence, evaluate_game_market_context

PERFORMANCE_MAX_AGE = timedelta(hours=24)
OFFENSE_MAX_AGE = timedelta(hours=4)
PERSONNEL_MAX_AGE = timedelta(hours=4)
WEATHER_MAX_AGE = timedelta(hours=2)
MIN_CONFIDENCE = 0.60


class _Evidence(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source: str = Field(min_length=1, max_length=160)
    source_record_id: str = Field(min_length=1, max_length=160)
    retrieved_at: datetime
    confidence: float = Field(ge=0, le=1)

    @field_validator("retrieved_at")
    @classmethod
    def aware_timestamp(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("evidence timestamps must include a timezone")
        return value.astimezone(UTC)

    @field_validator("confidence")
    @classmethod
    def finite_confidence(cls, value: float) -> float:
        if not isfinite(value):
            raise ValueError("confidence must be finite")
        return value


class DSTPerformanceEvidence(_Evidence):
    team: str = Field(min_length=2, max_length=3)
    pressure_rate: float = Field(ge=0, le=1)
    sack_rate: float = Field(ge=0, le=1)
    turnover_rate: float = Field(ge=0, le=1)

    @field_validator("team")
    @classmethod
    def normalize_team(cls, value: str) -> str:
        return value.strip().upper()


class OpponentOffenseEvidence(_Evidence):
    opponent_team: str = Field(min_length=2, max_length=3)
    quarterback_status: str = Field(min_length=1, max_length=24)
    offensive_line_availability: float = Field(ge=0, le=1)
    sacks_allowed_rate: float = Field(ge=0, le=1)
    turnover_rate: float = Field(ge=0, le=1)

    @field_validator("opponent_team")
    @classmethod
    def normalize_team(cls, value: str) -> str:
        return value.strip().upper()

    @field_validator("quarterback_status")
    @classmethod
    def normalize_status(cls, value: str) -> str:
        return value.strip().lower()


class DSTPersonnelEvidence(_Evidence):
    team: str = Field(min_length=2, max_length=3)
    defensive_starter_availability: float = Field(ge=0, le=1)
    injured_or_unavailable_starters: int = Field(ge=0, le=30)

    @field_validator("team")
    @classmethod
    def normalize_team(cls, value: str) -> str:
        return value.strip().upper()


class DSTWeatherEvidence(_Evidence):
    game_id: str = Field(min_length=1, max_length=160)
    team: str = Field(min_length=2, max_length=3)
    opponent_team: str = Field(min_length=2, max_length=3)
    kickoff_at: datetime
    indoor: bool
    wind_mph: float = Field(ge=0, le=100)
    gust_mph: float = Field(ge=0, le=150)
    precipitation_inches: float = Field(ge=0, le=10)
    temperature_f: float = Field(ge=-100, le=150)

    @field_validator("team", "opponent_team")
    @classmethod
    def normalize_team(cls, value: str) -> str:
        return value.strip().upper()

    @field_validator("kickoff_at")
    @classmethod
    def aware_kickoff(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("kickoff_at must include a timezone")
        return value.astimezone(UTC)


class DSTGateInput(BaseModel):
    """All mandatory evidence needed to admit a D/ST candidate to ranking."""

    model_config = ConfigDict(extra="forbid")

    game_id: str = Field(min_length=1, max_length=160)
    team: str = Field(min_length=2, max_length=3)
    opponent_team: str = Field(min_length=2, max_length=3)
    kickoff_at: datetime
    league_truth_verified: bool
    roster_eligibility_verified: bool
    performance: DSTPerformanceEvidence
    opponent_offense: OpponentOffenseEvidence
    defensive_personnel: DSTPersonnelEvidence
    weather: DSTWeatherEvidence
    market: GameMarketEvidence

    @field_validator("team", "opponent_team")
    @classmethod
    def normalize_team(cls, value: str) -> str:
        return value.strip().upper()

    @field_validator("kickoff_at")
    @classmethod
    def aware_kickoff(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("kickoff_at must include a timezone")
        return value.astimezone(UTC)

    @field_validator("opponent_team")
    @classmethod
    def distinct_teams(cls, value: str, info):
        team = info.data.get("team")
        if team and team == value:
            raise ValueError("D/ST team and opponent must be different")
        return value

    @field_validator("performance")
    @classmethod
    def performance_team_match(cls, value: DSTPerformanceEvidence, info):
        team = info.data.get("team")
        if team and value.team != team:
            raise ValueError("defensive performance evidence must match D/ST team")
        return value

    @field_validator("opponent_offense")
    @classmethod
    def opponent_match(cls, value: OpponentOffenseEvidence, info):
        opponent = info.data.get("opponent_team")
        if opponent and value.opponent_team != opponent:
            raise ValueError("opponent offense evidence must match opponent team")
        return value

    @field_validator("defensive_personnel")
    @classmethod
    def personnel_team_match(cls, value: DSTPersonnelEvidence, info):
        team = info.data.get("team")
        if team and value.team != team:
            raise ValueError("defensive personnel evidence must match D/ST team")
        return value

    @field_validator("weather")
    @classmethod
    def weather_game_match(cls, value: DSTWeatherEvidence, info):
        game_id = info.data.get("game_id")
        team = info.data.get("team")
        opponent = info.data.get("opponent_team")
        kickoff = info.data.get("kickoff_at")
        if game_id and value.game_id != game_id:
            raise ValueError("weather evidence must match exact game")
        if team and opponent and {value.team, value.opponent_team} != {team, opponent}:
            raise ValueError("weather evidence must match exact teams")
        if kickoff and value.kickoff_at != kickoff:
            raise ValueError("weather evidence must match exact kickoff")
        return value


def _fresh(record: _Evidence, now: datetime, maximum_age: timedelta, label: str) -> None:
    age = now - record.retrieved_at
    if age < timedelta(0) or age > maximum_age:
        raise ValueError(f"{label} evidence is stale or future-dated")


def evaluate_dst_gate(decision: DSTGateInput | dict, *, now: datetime | None = None) -> dict:
    """Return BLOCK, CAUTION or PASS; PASS means eligible for ranking only."""
    # Pydantic does not revalidate existing model instances by default. Round-trip
    # instances through plain data so nested evidence models are revalidated too.
    payload = decision.model_dump(mode="python") if isinstance(decision, DSTGateInput) else decision
    item = DSTGateInput.model_validate(payload)
    checked_at = now or datetime.now(UTC)
    if checked_at.tzinfo is None or checked_at.utcoffset() is None:
        raise ValueError("now must include a timezone")
    checked_at = checked_at.astimezone(UTC)
    if checked_at >= item.kickoff_at:
        raise ValueError("D/ST evidence gate must run before kickoff")

    if not item.league_truth_verified:
        raise ValueError("verified league truth is required")
    if not item.roster_eligibility_verified:
        raise ValueError("server-verified D/ST roster eligibility is required")

    _fresh(item.performance, checked_at, PERFORMANCE_MAX_AGE, "D/ST performance")
    _fresh(item.opponent_offense, checked_at, OFFENSE_MAX_AGE, "opponent offense")
    _fresh(item.defensive_personnel, checked_at, PERSONNEL_MAX_AGE, "defensive personnel")
    _fresh(item.weather, checked_at, WEATHER_MAX_AGE, "stadium weather")
    if item.market.game_id != item.game_id or item.market.kickoff_at != item.kickoff_at:
        raise ValueError("sportsbook market evidence must match exact game and kickoff")
    if {item.market.home_team, item.market.away_team} != {item.team, item.opponent_team}:
        raise ValueError("sportsbook market evidence must match exact teams")
    market_context = evaluate_game_market_context(
        item.market,
        team=item.team,
        opponent_team=item.opponent_team,
        position_group="DST",
        now=checked_at,
    )

    blockers = []
    warnings = []
    qb_status = item.opponent_offense.quarterback_status
    if qb_status in {"unknown", "not_reported", "out", "inactive"}:
        blockers.append(
            "opponent quarterback status is unknown or unavailable; "
            "resolve starter identity/status"
        )
    elif qb_status in {"questionable", "doubtful"}:
        warnings.append("opponent quarterback availability is uncertain")
    if item.opponent_offense.offensive_line_availability < 0.80:
        warnings.append("opponent offensive-line availability is reduced")
    if item.defensive_personnel.defensive_starter_availability < 0.80:
        warnings.append("D/ST starter availability is reduced")
    if item.weather.indoor:
        weather_note = "indoor stadium reduces direct weather exposure"
    else:
        weather_note = "outdoor weather evaluated for kickoff"
        if item.weather.wind_mph >= 20 or item.weather.gust_mph >= 25:
            warnings.append("wind or gusts may increase game volatility")
        if item.weather.precipitation_inches >= 0.10:
            warnings.append("precipitation may affect ball security and game conditions")

    evidence = [item.performance, item.opponent_offense, item.defensive_personnel, item.weather]
    confidence = min([entry.confidence for entry in evidence] + [item.market.confidence])
    if confidence < MIN_CONFIDENCE:
        warnings.append("one or more D/ST evidence sources have low confidence")

    status = "BLOCK" if blockers else "CAUTION" if warnings else "PASS"
    return {
        "gate": "dst_pre_ranking",
        "status": status,
        "recommended_action": "do_not_rank" if blockers else (
            "rank_only_with_risk_disclosure" if warnings else "eligible_for_ranking"
        ),
        "game_id": item.game_id,
        "team": item.team,
        "opponent_team": item.opponent_team,
        "kickoff_at": item.kickoff_at.isoformat(),
        "defensive_performance": {
            "pressure_rate": item.performance.pressure_rate,
            "sack_rate": item.performance.sack_rate,
            "turnover_rate": item.performance.turnover_rate,
        },
        "opponent_offense": {
            "quarterback_status": qb_status,
            "offensive_line_availability": item.opponent_offense.offensive_line_availability,
            "sacks_allowed_rate": item.opponent_offense.sacks_allowed_rate,
            "turnover_rate": item.opponent_offense.turnover_rate,
        },
        "defensive_personnel": {
            "starter_availability": item.defensive_personnel.defensive_starter_availability,
            "injured_or_unavailable_starters": (
                item.defensive_personnel.injured_or_unavailable_starters
            ),
        },
        "weather_note": weather_note,
        "weather": {
            "indoor": item.weather.indoor,
            "wind_mph": item.weather.wind_mph,
            "gust_mph": item.weather.gust_mph,
            "precipitation_inches": item.weather.precipitation_inches,
            "temperature_f": item.weather.temperature_f,
        },
        "market_context": market_context,
        "evidence_confidence": round(confidence, 4),
        "evidence_provenance": {
            "defensive_performance": {
                "source": item.performance.source,
                "source_record_id": item.performance.source_record_id,
                "retrieved_at": item.performance.retrieved_at.isoformat(),
            },
            "opponent_offense": {
                "source": item.opponent_offense.source,
                "source_record_id": item.opponent_offense.source_record_id,
                "retrieved_at": item.opponent_offense.retrieved_at.isoformat(),
            },
            "defensive_personnel": {
                "source": item.defensive_personnel.source,
                "source_record_id": item.defensive_personnel.source_record_id,
                "retrieved_at": item.defensive_personnel.retrieved_at.isoformat(),
            },
            "weather": {
                "source": item.weather.source,
                "source_record_id": item.weather.source_record_id,
                "retrieved_at": item.weather.retrieved_at.isoformat(),
            },
            "sportsbook_market": {
                "source": item.market.sportsbook,
                "source_record_id": item.market.source_record_id,
                "retrieved_at": item.market.retrieved_at.isoformat(),
            },
        },
        "blockers": blockers,
        "warnings": warnings,
        "limitations": [
            (
                "PASS admits a candidate to ranking; it is not a projection or "
                "start/sit recommendation."
            ),
            (
                "Market totals are contextual evidence and cannot replace defensive "
                "pressure, sacks, turnovers or personnel."
            ),
            "No scoring weights or win probabilities are calculated by this gate.",
            "All feeds must be independently authenticated and validated by provider adapters.",
        ],
        "checked_at": checked_at.isoformat(),
    }
