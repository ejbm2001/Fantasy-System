"""Evidence-gated, scenario-based waiver add/drop comparison.

This module computes transparent projected point deltas from supplied evidence.
It does not invent scenario probabilities, player projections, or a composite score.
"""

from datetime import UTC, datetime, timedelta
from math import isfinite

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy.orm import Session

from app.services.waiver_accuracy import record_waiver_decision
from app.services.waiver_availability import WaiverPoolSnapshot, evaluate_waiver_move_eligibility

WAIVER_EVIDENCE_MAX_AGE = {
    "team_assignment": timedelta(hours=24),
    "transaction": timedelta(hours=6),
    "injury": timedelta(hours=4),
    "depth_chart": timedelta(hours=12),
    "player_usage": timedelta(hours=24),
    "opponent_defense": timedelta(hours=24),
    "schedule": timedelta(days=7),
}
WAIVER_MIN_CONFIDENCE = 0.60
REQUIRED_EVIDENCE = {
    "team_assignment",
    "transaction",
    "injury",
    "depth_chart",
    "player_usage",
    "opponent_defense",
    "schedule",
}


class WaiverEvidence(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: str = Field(min_length=1, max_length=40)
    source: str = Field(min_length=1, max_length=160)
    source_record_id: str = Field(min_length=1, max_length=160)
    retrieved_at: datetime
    state: str = Field(pattern="^(verified|inferred|unknown|conflicted)$")
    confidence: float = Field(ge=0, le=1)

    @field_validator("retrieved_at")
    @classmethod
    def aware_timestamp(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("waiver evidence timestamps must include a timezone")
        return value.astimezone(UTC)

    @field_validator("confidence")
    @classmethod
    def finite_confidence(cls, value: float) -> float:
        if not isfinite(value):
            raise ValueError("waiver evidence confidence must be finite")
        return value

    @field_validator("category")
    @classmethod
    def normalize_category(cls, value: str) -> str:
        return value.strip().lower()


class WaiverPlayerContext(BaseModel):
    model_config = ConfigDict(extra="forbid")

    player_id: str = Field(min_length=1, max_length=160)
    position: str = Field(min_length=1, max_length=8)
    nfl_team: str = Field(min_length=2, max_length=3)
    snap_share: float | None = Field(default=None, ge=0, le=1)
    route_participation: float | None = Field(default=None, ge=0, le=1)
    target_share: float | None = Field(default=None, ge=0, le=1)
    carry_share: float | None = Field(default=None, ge=0, le=1)
    red_zone_opportunities_per_game: float | None = Field(default=None, ge=0, le=20)
    role_summary: str = Field(min_length=1, max_length=500)
    schedule_opponents: list[str] = Field(min_length=1, max_length=6)
    bye_weeks: list[int] = Field(default_factory=list, max_length=6)
    evidence: list[WaiverEvidence] = Field(min_length=1)

    @field_validator("player_id")
    @classmethod
    def normalize_id(cls, value: str) -> str:
        return value.strip()

    @field_validator("position", "nfl_team")
    @classmethod
    def normalize_code(cls, value: str) -> str:
        return value.strip().upper()

    @model_validator(mode="after")
    def unique_schedule(self):
        if len(set(self.bye_weeks)) != len(self.bye_weeks):
            raise ValueError("bye weeks must be unique")
        if any(week < 1 or week > 22 for week in self.bye_weeks):
            raise ValueError("bye week is outside the supported NFL season range")
        if any(not opponent.strip() for opponent in self.schedule_opponents):
            raise ValueError("schedule opponent IDs cannot be blank")
        categories = [item.category for item in self.evidence]
        if len(categories) != len(set(categories)):
            raise ValueError("player evidence categories must be unique")
        if not any(
            value is not None
            for value in (
                self.snap_share,
                self.route_participation,
                self.target_share,
                self.carry_share,
                self.red_zone_opportunities_per_game,
            )
        ):
            raise ValueError("at least one sourced player usage metric is required")
        return self


class WaiverScenario(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=80)
    probability: float = Field(gt=0, le=1)
    add_weekly_points: list[float] = Field(min_length=1, max_length=6)
    drop_weekly_points: list[float] = Field(min_length=1, max_length=6)

    @field_validator("probability", mode="before")
    @classmethod
    def finite_probability(cls, value: float) -> float:
        if not isfinite(float(value)):
            raise ValueError("scenario probability must be finite")
        return value

    @field_validator("add_weekly_points", "drop_weekly_points")
    @classmethod
    def finite_points(cls, values: list[float]) -> list[float]:
        if any(not isfinite(float(value)) for value in values):
            raise ValueError("scenario projections must be finite")
        return values


class WaiverOptimizationInput(BaseModel):
    """A verified add/drop pair and explicit scenario projections for one league."""

    model_config = ConfigDict(extra="forbid")

    owner_id: str = Field(min_length=1, max_length=160)
    provider: str = Field(min_length=1, max_length=40)
    league_id: str = Field(min_length=1, max_length=160)
    season: int = Field(ge=2000, le=2100)
    week: int = Field(ge=1, le=22)
    league_configuration_hash: str = Field(pattern=r"^[a-fA-F0-9]{64}$")
    move_intent: str = Field(pattern="^(temporary|permanent)$")
    short_term_weeks: int = Field(default=1, ge=1, le=6)
    positional_need: str = Field(pattern="^(critical|normal|low)$")
    waiver_priority: int | None = Field(default=None, ge=1)
    add_player: WaiverPlayerContext
    drop_player: WaiverPlayerContext
    scenarios: list[WaiverScenario] = Field(min_length=2, max_length=20)
    checked_at: datetime

    @field_validator("checked_at")
    @classmethod
    def aware_checked_at(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("checked_at must include a timezone")
        return value.astimezone(UTC)

    @model_validator(mode="after")
    def validate_comparison(self):
        if self.add_player.player_id == self.drop_player.player_id:
            raise ValueError("add and drop players must be different")
        if len(self.scenarios[0].add_weekly_points) != len(self.scenarios[0].drop_weekly_points):
            raise ValueError("add and drop projection horizons must match")
        horizon = len(self.scenarios[0].add_weekly_points)
        if any(
            len(item.add_weekly_points) != horizon or len(item.drop_weekly_points) != horizon
            for item in self.scenarios
        ):
            raise ValueError("all scenarios must use the same weekly horizon")
        if horizon < self.short_term_weeks:
            raise ValueError("projection horizon must cover short_term_weeks")
        if abs(sum(item.probability for item in self.scenarios) - 1.0) > 1e-6:
            raise ValueError("scenario probabilities must sum to 1")
        return self


def _validate_player_evidence(player: WaiverPlayerContext, now: datetime) -> list[str]:
    issues = []
    by_category = {item.category: item for item in player.evidence}
    missing = REQUIRED_EVIDENCE - set(by_category)
    for category in sorted(missing):
        issues.append(f"{player.player_id}: missing {category} evidence")
    for category, record in by_category.items():
        if record.state != "verified":
            issues.append(f"{player.player_id}: {category} evidence is {record.state}")
        age = now - record.retrieved_at
        maximum_age = WAIVER_EVIDENCE_MAX_AGE.get(category, timedelta(hours=6))
        if age < timedelta(0) or age > maximum_age:
            issues.append(f"{player.player_id}: {category} evidence is stale or future-dated")
    return issues


def optimize_waiver_move(
    session: Session,
    decision: WaiverOptimizationInput | dict,
    *,
    pool: WaiverPoolSnapshot | None,
    now: datetime | None = None,
) -> dict:
    """Return scenario-weighted add/drop value, never a fabricated confidence score."""
    payload = (
        decision.model_dump(mode="python")
        if isinstance(decision, WaiverOptimizationInput)
        else decision
    )
    item = WaiverOptimizationInput.model_validate(payload)
    checked_at = now or item.checked_at
    if checked_at.tzinfo is None or checked_at.utcoffset() is None:
        raise ValueError("now must include a timezone")
    checked_at = checked_at.astimezone(UTC)
    if checked_at < item.checked_at:
        raise ValueError("optimizer clock cannot precede the decision snapshot")
    eligibility = evaluate_waiver_move_eligibility(
        session,
        owner_id=item.owner_id,
        provider=item.provider,
        league_id=item.league_id,
        season=item.season,
        add_player_id=item.add_player.player_id,
        drop_player_id=item.drop_player.player_id,
        pool=pool,
        now=checked_at,
    )
    if eligibility.status != "allow":
        raise ValueError("; ".join(eligibility.reasons))

    blockers = _validate_player_evidence(item.add_player, checked_at)
    blockers.extend(_validate_player_evidence(item.drop_player, checked_at))
    if blockers:
        raise ValueError("; ".join(blockers))

    horizon = len(item.scenarios[0].add_weekly_points)
    short_weeks = item.short_term_weeks
    expected_weekly_delta = []
    for week_index in range(horizon):
        expected_weekly_delta.append(
            sum(
                scenario.probability
                * (scenario.add_weekly_points[week_index] - scenario.drop_weekly_points[week_index])
                for scenario in item.scenarios
            )
        )
    short_term_delta = sum(expected_weekly_delta[:short_weeks])
    full_horizon_delta = sum(expected_weekly_delta)
    tail_delta = full_horizon_delta - short_term_delta

    scenario_results = []
    positive_probability = 0.0
    short_term_positive_probability = 0.0
    for scenario in item.scenarios:
        add_total = sum(scenario.add_weekly_points)
        drop_total = sum(scenario.drop_weekly_points)
        delta = add_total - drop_total
        if delta > 0:
            positive_probability += scenario.probability
        short_delta = sum(scenario.add_weekly_points[:short_weeks]) - sum(
            scenario.drop_weekly_points[:short_weeks]
        )
        if short_delta > 0:
            short_term_positive_probability += scenario.probability
        scenario_results.append(
            {
                "scenario": scenario.name,
                "probability": scenario.probability,
                "add_projected_points": round(add_total, 4),
                "drop_projected_points": round(drop_total, 4),
                "net_points_delta": round(delta, 4),
            }
        )

    confidence = min(
        evidence.confidence
        for player in (item.add_player, item.drop_player)
        for evidence in player.evidence
    )
    if confidence < WAIVER_MIN_CONFIDENCE:
        blockers.append(
            "one or more required evidence sources are below the minimum confidence threshold"
        )

    if blockers:
        recommendation = "blocked"
    elif item.move_intent == "temporary":
        recommendation = "add" if short_term_delta > 0 else "hold"
    else:
        recommendation = "add" if full_horizon_delta > 0 else "hold"

    return {
        "model_version": "dna-waiver-scenario-1",
        "waiver_eligibility": {
            "status": eligibility.status,
            "pool_retrieved_at": (
                eligibility.pool_retrieved_at.isoformat()
                if eligibility.pool_retrieved_at is not None
                else None
            ),
        },
        "status": "BLOCK" if blockers else "EVALUATED",
        "recommendation": recommendation,
        "move_intent": item.move_intent,
        "owner_id": item.owner_id,
        "provider": item.provider.lower(),
        "league_id": item.league_id,
        "season": item.season,
        "week": item.week,
        "add_player_id": item.add_player.player_id,
        "drop_player_id": item.drop_player.player_id,
        "positional_need": item.positional_need,
        "waiver_priority": item.waiver_priority,
        "short_term_weeks": short_weeks,
        "projection_horizon_weeks": horizon,
        "expected_weekly_point_delta": [round(value, 4) for value in expected_weekly_delta],
        "expected_short_term_delta": round(short_term_delta, 4),
        "expected_full_horizon_delta": round(full_horizon_delta, 4),
        "expected_tail_delta": round(tail_delta, 4),
        "probability_add_outscores_drop_short_term": round(short_term_positive_probability, 6),
        "probability_add_outscores_drop_over_horizon": round(positive_probability, 6),
        "scenario_results": scenario_results,
        "evidence_confidence_floor": round(confidence, 4),
        "evidence_provenance": {
            player.player_id: [
                {
                    "category": evidence.category,
                    "source": evidence.source,
                    "source_record_id": evidence.source_record_id,
                    "retrieved_at": evidence.retrieved_at.isoformat(),
                    "confidence": evidence.confidence,
                }
                for evidence in player.evidence
            ]
            for player in (item.add_player, item.drop_player)
        },
        "advantages": [
            (
                "Expected value is computed from explicit scenario probabilities "
                "and supplied weekly projections."
            ),
            (
                "Short-term and full-horizon value are shown separately to expose "
                "temporary versus permanent move trade-offs."
            ),
        ],
        "risks": [
            (
                "Scenario probabilities and player projections are upstream inputs "
                "and are not independently calibrated here."
            ),
            (
                "Future-week weather and market lines are not inferred when reliable "
                "forecasts or odds are unavailable."
            ),
            (
                "A positive point delta does not automatically outweigh roster "
                "scarcity, waiver priority, or future flexibility."
            ),
        ],
        "uncertainty": {
            "scenario_probability_basis": "explicit_upstream_inputs",
            "probability_is_calibrated": False,
            "confidence_is_calibrated": False,
        },
        "blockers": blockers,
        "checked_at": checked_at.isoformat(),
    }


def evaluate_and_record_waiver_candidate(
    session: Session,
    decision: WaiverOptimizationInput | dict,
    *,
    pool: WaiverPoolSnapshot | None,
    decision_key: str,
    roster_snapshot: dict,
    waiver_deadline_at: datetime,
    now: datetime | None = None,
) -> dict:
    """Evaluate a verified waiver move and capture its immutable pre-deadline proof.

    Blocked evaluations are returned but never recorded as recommendations.
    The caller must provide the provider-observed roster snapshot and deadline.
    """
    payload = (
        decision.model_dump(mode="python")
        if isinstance(decision, WaiverOptimizationInput)
        else decision
    )
    item = WaiverOptimizationInput.model_validate(payload)
    checked_at = now or item.checked_at
    result = optimize_waiver_move(session, item, pool=pool, now=checked_at)
    if result["status"] != "EVALUATED":
        result["ledger_capture"] = {"status": "not_recorded", "reason": "evaluation_blocked"}
        return result

    expected_add_points = sum(
        scenario.probability * scenario.add_weekly_points[0]
        for scenario in item.scenarios
    )
    expected_drop_points = sum(
        scenario.probability * scenario.drop_weekly_points[0]
        for scenario in item.scenarios
    )
    evidence_snapshot = {
        "optimizer_result": result,
        "decision_input": item.model_dump(mode="json"),
    }
    row = record_waiver_decision(
        session,
        owner_id=item.owner_id,
        decision_key=decision_key,
        league_id=item.league_id,
        league_configuration_hash=item.league_configuration_hash,
        season=item.season,
        week=item.week,
        add_player_id=item.add_player.player_id,
        drop_player_id=item.drop_player.player_id,
        waiver_priority=item.waiver_priority,
        move_intent=item.move_intent,
        short_term_weeks=item.short_term_weeks,
        model_version=result["model_version"],
        add_projected_points=expected_add_points,
        drop_projected_points=expected_drop_points,
        roster_snapshot=roster_snapshot,
        evidence_snapshot=evidence_snapshot,
        issued_at=item.checked_at,
        waiver_deadline_at=waiver_deadline_at,
        now=checked_at,
    )
    result["ledger_capture"] = {
        "status": "recorded",
        "decision_id": row.id,
        "decision_digest": row.decision_digest,
        "decision_key": row.decision_key,
    }
    return result
