"""Mandatory evidence gate for kicker rankings and start/sit decisions."""

from datetime import UTC, datetime, timedelta
from math import isfinite

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.services.market_environment import GameMarketEvidence, evaluate_game_market_context

WEATHER_MAX_AGE = timedelta(hours=2)
KICKER_STATUS_MAX_AGE = timedelta(hours=2)
OFFENSIVE_PERSONNEL_MAX_AGE = timedelta(hours=4)
OPPONENT_DEFENSE_MAX_AGE = timedelta(hours=12)


class KickerEvidenceBase(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source: str = Field(min_length=1, max_length=200)
    source_record_id: str = Field(min_length=1, max_length=160)
    retrieved_at: datetime
    confidence: float = Field(ge=0, le=1)

    @field_validator("retrieved_at")
    @classmethod
    def require_aware_timestamp(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("kicker evidence timestamps must include a timezone")
        return value.astimezone(UTC)

    @field_validator("confidence")
    @classmethod
    def require_finite_confidence(cls, value: float) -> float:
        if not isfinite(value):
            raise ValueError("kicker evidence confidence must be finite")
        return value


class KickerWeatherEvidence(KickerEvidenceBase):
    stadium: str = Field(min_length=1, max_length=160)
    forecast_for_kickoff_at: datetime
    indoor: bool
    wind_mph: float = Field(ge=0, le=100)
    gust_mph: float = Field(ge=0, le=150)
    precipitation_inches: float = Field(ge=0, le=10)
    temperature_f: float = Field(ge=-100, le=150)

    @field_validator("forecast_for_kickoff_at")
    @classmethod
    def require_aware_kickoff(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("weather forecast kickoff must include a timezone")
        return value.astimezone(UTC)

    @field_validator("wind_mph", "gust_mph", "precipitation_inches", "temperature_f")
    @classmethod
    def require_finite_weather(cls, value: float) -> float:
        if not isfinite(value):
            raise ValueError("weather measurements must be finite")
        return value


class KickerAvailabilityEvidence(KickerEvidenceBase):
    kicker_id: str = Field(min_length=1, max_length=160)
    status: str = Field(min_length=1, max_length=24)
    practice_status: str = Field(min_length=1, max_length=24)
    game_designation: str = Field(min_length=1, max_length=24)

    @field_validator("status", "practice_status", "game_designation")
    @classmethod
    def normalize_status(cls, value: str) -> str:
        normalized = value.strip().lower().replace(" ", "_")
        allowed = {
            "active",
            "probable",
            "questionable",
            "doubtful",
            "out",
            "full",
            "limited",
            "did_not_practice",
            "unknown",
            "none",
        }
        if normalized not in allowed:
            raise ValueError("kicker status must be a recognized availability state")
        return normalized


class OffensivePersonnelEvidence(KickerEvidenceBase):
    team: str = Field(min_length=2, max_length=3)
    quarterback_status: str = Field(min_length=1, max_length=24)
    quarterback_availability: float = Field(ge=0, le=1)
    offensive_line_availability: float = Field(ge=0, le=1)
    key_weapon_availability: float = Field(ge=0, le=1)

    @field_validator("team")
    @classmethod
    def normalize_team(cls, value: str) -> str:
        return value.strip().upper()

    @field_validator("quarterback_status")
    @classmethod
    def normalize_quarterback_status(cls, value: str) -> str:
        normalized = value.strip().lower()
        allowed = {"active", "probable", "questionable", "doubtful", "out", "unknown"}
        if normalized not in allowed:
            raise ValueError("quarterback_status must be a recognized availability state")
        return normalized

    @field_validator(
        "quarterback_availability",
        "offensive_line_availability",
        "key_weapon_availability",
    )
    @classmethod
    def require_finite_availability(cls, value: float) -> float:
        if not isfinite(value):
            raise ValueError("personnel availability metrics must be finite")
        return value


class OpponentKickerDefenseEvidence(KickerEvidenceBase):
    opponent_team: str = Field(min_length=2, max_length=3)
    field_goal_block_rate: float = Field(ge=0, le=1)
    red_zone_td_rate_allowed: float = Field(ge=0, le=1)
    field_goal_attempts_allowed_per_game: float = Field(ge=0, le=10)

    @field_validator("opponent_team")
    @classmethod
    def normalize_team(cls, value: str) -> str:
        return value.strip().upper()

    @field_validator(
        "field_goal_block_rate",
        "red_zone_td_rate_allowed",
        "field_goal_attempts_allowed_per_game",
    )
    @classmethod
    def require_finite_defense_metrics(cls, value: float) -> float:
        if not isfinite(value):
            raise ValueError("opponent defense metrics must be finite")
        return value


class KickerGateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kicker_id: str = Field(min_length=1, max_length=160)
    team: str = Field(min_length=2, max_length=3)
    opponent_team: str = Field(min_length=2, max_length=3)
    league_truth_verified: bool
    roster_eligibility_verified: bool
    lineup_lock_at: datetime
    kickoff_at: datetime
    weather: KickerWeatherEvidence
    kicker_availability: KickerAvailabilityEvidence
    offensive_personnel: OffensivePersonnelEvidence
    opponent_defense: OpponentKickerDefenseEvidence
    market_evidence: GameMarketEvidence

    @field_validator("team", "opponent_team")
    @classmethod
    def normalize_team(cls, value: str) -> str:
        return value.strip().upper()

    @field_validator("lineup_lock_at", "kickoff_at")
    @classmethod
    def require_aware_timestamps(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("kicker decision timestamps must include a timezone")
        return value.astimezone(UTC)

    @model_validator(mode="after")
    def validate_evidence_identity(self):
        if self.weather.forecast_for_kickoff_at != self.kickoff_at:
            raise ValueError("weather forecast must be for the kicker's exact kickoff")
        if self.kicker_availability.kicker_id != self.kicker_id:
            raise ValueError("kicker availability evidence must match the kicker")
        if self.offensive_personnel.team != self.team:
            raise ValueError("offensive personnel evidence must match the kicker's team")
        if self.opponent_defense.opponent_team != self.opponent_team:
            raise ValueError("opponent defense evidence must match the kicker's opponent")
        if self.market_evidence.kickoff_at != self.kickoff_at:
            raise ValueError("sportsbook market evidence must match the kicker's exact kickoff")
        if {self.team, self.opponent_team} != {
            self.market_evidence.home_team,
            self.market_evidence.away_team,
        }:
            raise ValueError("sportsbook market evidence must match the kicker's exact game")
        if self.lineup_lock_at > self.kickoff_at:
            raise ValueError("lineup lock must be no later than kickoff")
        return self


def _freshness_reason(
    evidence: KickerEvidenceBase,
    *,
    now: datetime,
    maximum_age: timedelta,
    label: str,
) -> str | None:
    age = now - evidence.retrieved_at
    if age < timedelta(0) or age > maximum_age:
        return f"{label} evidence is stale or future-dated"
    return None


def evaluate_kicker_gate(
    decision: KickerGateInput,
    *,
    now: datetime | None = None,
) -> dict:
    """Fail closed on missing/stale evidence; surface weather/personnel/opponent risks."""
    checked_at = now or datetime.now(UTC)
    if checked_at.tzinfo is None or checked_at.utcoffset() is None:
        raise ValueError("now must include a timezone")
    checked_at = checked_at.astimezone(UTC)

    blockers = []
    warnings = []
    risk_flags = []

    if not decision.league_truth_verified:
        blockers.append("verified league truth is required")
    if not decision.roster_eligibility_verified:
        blockers.append("server-verified kicker roster eligibility is required")
    if checked_at >= decision.lineup_lock_at:
        blockers.append("kicker analysis must be completed before lineup lock")
    if checked_at >= decision.kickoff_at:
        blockers.append("kicker analysis must be completed before kickoff")

    for evidence, maximum_age, label in (
        (decision.weather, WEATHER_MAX_AGE, "stadium weather"),
        (decision.kicker_availability, KICKER_STATUS_MAX_AGE, "kicker health and practice"),
        (decision.offensive_personnel, OFFENSIVE_PERSONNEL_MAX_AGE, "offensive personnel"),
        (decision.opponent_defense, OPPONENT_DEFENSE_MAX_AGE, "opponent defense"),
    ):
        reason = _freshness_reason(
            evidence,
            now=checked_at,
            maximum_age=maximum_age,
            label=label,
        )
        if reason:
            blockers.append(reason)

    try:
        market_context = evaluate_game_market_context(
            decision.market_evidence,
            team=decision.team,
            opponent_team=decision.opponent_team,
            position_group="K",
            now=checked_at,
        )
    except ValueError as exc:
        blockers.append(str(exc))
        market_context = {"status": "unavailable", "blockers": [str(exc)]}
    for signal in market_context.get("unfavorable_context", []):
        warnings.append(f"sportsbook market context: {signal}")
        risk_flags.append(f"market_{signal}")

    kicker = decision.kicker_availability
    if kicker.status == "out" or kicker.game_designation == "out":
        blockers.append("kicker is ruled out")
    elif kicker.status == "doubtful" or kicker.game_designation == "doubtful":
        blockers.append("kicker has a doubtful game status")
    elif kicker.status in {"questionable", "unknown"} or kicker.game_designation in {
        "questionable",
        "unknown",
    }:
        warnings.append("kicker availability is uncertain")
        risk_flags.append("kicker_availability_uncertain")

    if kicker.practice_status == "did_not_practice":
        warnings.append("kicker did not practice")
        risk_flags.append("kicker_did_not_practice")
    elif kicker.practice_status in {"limited", "unknown"}:
        warnings.append("kicker practice participation is limited or unknown")
        risk_flags.append("kicker_limited_or_unknown_practice")

    weather = decision.weather
    if weather.indoor:
        risk_flags.append("indoor_stadium_weather_exposure_reduced")
    else:
        if weather.wind_mph >= 15 or weather.gust_mph >= 20:
            warnings.append("wind may reduce long-range field-goal reliability")
            risk_flags.append("wind_risk")
        if weather.gust_mph >= 25:
            warnings.append("strong gusts create elevated kicking volatility")
            risk_flags.append("strong_gusts")
        if weather.precipitation_inches >= 0.10:
            warnings.append("precipitation may affect footing and ball handling")
            risk_flags.append("precipitation")
        if weather.temperature_f <= 20:
            warnings.append("cold conditions may affect kicking distance")
            risk_flags.append("cold_temperature")
        elif weather.temperature_f >= 95:
            warnings.append("extreme heat may affect game conditions")
            risk_flags.append("extreme_heat")

    personnel = decision.offensive_personnel
    if personnel.quarterback_status in {"out", "doubtful"}:
        warnings.append("starting quarterback availability is a material scoring risk")
        risk_flags.append("quarterback_availability")
    elif personnel.quarterback_status in {"questionable", "unknown"}:
        warnings.append("quarterback availability is uncertain")
        risk_flags.append("quarterback_availability")
    if personnel.quarterback_availability < 0.80:
        warnings.append("quarterback availability is below the normal full-strength threshold")
        risk_flags.append("quarterback_personnel_reduced")
    if personnel.offensive_line_availability < 0.80:
        warnings.append("offensive-line availability is reduced")
        risk_flags.append("offensive_line_availability")
    if personnel.key_weapon_availability < 0.80:
        warnings.append("key scoring-weapon availability is reduced")
        risk_flags.append("key_weapon_availability")

    defense = decision.opponent_defense
    if defense.field_goal_block_rate >= 0.08:
        warnings.append("opponent has an elevated field-goal block rate")
        risk_flags.append("opponent_field_goal_block_rate")
    if defense.red_zone_td_rate_allowed >= 0.65:
        warnings.append("opponent red-zone defense may reduce field-goal opportunities")
        risk_flags.append("opponent_red_zone_defense")

    confidence = min(
        decision.weather.confidence,
        kicker.confidence,
        personnel.confidence,
        defense.confidence,
        decision.market_evidence.confidence,
    )
    if confidence < 0.60:
        warnings.append("one or more kicker evidence sources have low confidence")
        risk_flags.append("low_evidence_confidence")

    if blockers:
        status = "BLOCK"
        action = "do_not_rank"
    elif warnings:
        status = "CAUTION"
        action = "rank_only_with_risk_disclosure"
    else:
        status = "PASS"
        action = "eligible_for_ranking"

    return {
        "gate": "kicker_pre_finalization",
        "status": status,
        "recommended_action": action,
        "kicker_id": decision.kicker_id,
        "team": decision.team,
        "opponent_team": decision.opponent_team,
        "stadium": decision.weather.stadium,
        "indoor": decision.weather.indoor,
        "kickoff_at": decision.kickoff_at.isoformat(),
        "lineup_lock_at": decision.lineup_lock_at.isoformat(),
        "weather": {
            "wind_mph": decision.weather.wind_mph,
            "gust_mph": decision.weather.gust_mph,
            "precipitation_inches": decision.weather.precipitation_inches,
            "temperature_f": decision.weather.temperature_f,
        },
        "kicker_status": {
            "status": kicker.status,
            "practice_status": kicker.practice_status,
            "game_designation": kicker.game_designation,
        },
        "offensive_personnel": {
            "quarterback_status": personnel.quarterback_status,
            "quarterback_availability": personnel.quarterback_availability,
            "offensive_line_availability": personnel.offensive_line_availability,
            "key_weapon_availability": personnel.key_weapon_availability,
        },
        "opponent_defense": {
            "field_goal_block_rate": defense.field_goal_block_rate,
            "red_zone_td_rate_allowed": defense.red_zone_td_rate_allowed,
            "field_goal_attempts_allowed_per_game": defense.field_goal_attempts_allowed_per_game,
        },
        "market_context": market_context,
        "evidence_confidence": round(confidence, 4),
        "evidence_provenance": {
            "weather": {
                "source": decision.weather.source,
                "source_record_id": decision.weather.source_record_id,
                "retrieved_at": decision.weather.retrieved_at.isoformat(),
            },
            "kicker_availability": {
                "source": kicker.source,
                "source_record_id": kicker.source_record_id,
                "retrieved_at": kicker.retrieved_at.isoformat(),
            },
            "offensive_personnel": {
                "source": personnel.source,
                "source_record_id": personnel.source_record_id,
                "retrieved_at": personnel.retrieved_at.isoformat(),
            },
            "opponent_defense": {
                "source": defense.source,
                "source_record_id": defense.source_record_id,
                "retrieved_at": defense.retrieved_at.isoformat(),
            },
            "sportsbook_market": {
                "sportsbook": decision.market_evidence.sportsbook,
                "source_record_id": decision.market_evidence.source_record_id,
                "retrieved_at": decision.market_evidence.retrieved_at.isoformat(),
            },
        },
        "blockers": blockers,
        "warnings": warnings,
        "risk_flags": sorted(set(risk_flags)),
        "checked_at": checked_at.isoformat(),
        "limitations": [
            "Weather and personnel risk thresholds are transparent heuristics, not calibrated "
            "scoring coefficients.",
            "This gate verifies evidence and surfaces risk; it does not independently project "
            "kicker fantasy points.",
            "Live weather, injury and team personnel feeds must populate the evidence before "
            "a real ranking can pass.",
        ],
    }
