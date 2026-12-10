"""Capture and score immutable waiver add/drop counterfactuals."""

from __future__ import annotations

import math
from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.predictions import WaiverDecisionOutcomeRow, WaiverDecisionRow
from app.services.prediction_ledger import prediction_digest


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("timestamps must include a timezone")
    return value.astimezone(UTC)


def _stored_utc(value: datetime) -> datetime:
    """Normalize SQLite-loaded naive DateTime values, which represent stored UTC."""
    if value.tzinfo is None or value.utcoffset() is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _finite(value: float, field: str) -> float:
    result = float(value)
    if not math.isfinite(result):
        raise ValueError(f"{field} must be finite")
    return result


def record_waiver_decision(
    session: Session,
    *,
    owner_id: str,
    decision_key: str,
    league_id: str,
    league_configuration_hash: str,
    season: int,
    week: int,
    add_player_id: str,
    drop_player_id: str,
    waiver_priority: int | None,
    move_intent: str,
    short_term_weeks: int,
    model_version: str,
    add_projected_points: float,
    drop_projected_points: float,
    roster_snapshot: dict,
    evidence_snapshot: dict,
    issued_at: datetime,
    waiver_deadline_at: datetime,
    now: datetime | None = None,
) -> WaiverDecisionRow:
    """Persist a recommendation before waiver processing; never rewrite its context."""
    captured_at = _utc(now or datetime.now(UTC))
    issued = _utc(issued_at)
    deadline = _utc(waiver_deadline_at)
    if not owner_id or not decision_key or not league_id or not model_version:
        raise ValueError("owner, decision key, league and model version are required")
    if len(league_configuration_hash) != 64 or any(
        char not in "0123456789abcdef" for char in league_configuration_hash.lower()
    ):
        raise ValueError("league configuration hash must be a SHA-256 digest")
    if not add_player_id or not drop_player_id or add_player_id == drop_player_id:
        raise ValueError("a distinct add player and drop player are required")
    if move_intent not in {"temporary", "permanent"}:
        raise ValueError("move_intent must be temporary or permanent")
    if not 1 <= short_term_weeks <= 6:
        raise ValueError("short_term_weeks must be between 1 and 6")
    if waiver_priority is not None and waiver_priority < 1:
        raise ValueError("waiver_priority must be positive")
    if issued > captured_at:
        raise ValueError("waiver decision cannot be issued in the future")
    add_points = _finite(add_projected_points, "add_projected_points")
    drop_points = _finite(drop_projected_points, "drop_projected_points")
    roster = dict(roster_snapshot)
    evidence = dict(evidence_snapshot)
    digest_payload = {
        "owner_id": owner_id,
        "decision_key": decision_key,
        "league_id": league_id,
        "league_configuration_hash": league_configuration_hash,
        "season": season,
        "week": week,
        "add_player_id": add_player_id,
        "drop_player_id": drop_player_id,
        "waiver_priority": waiver_priority,
        "move_intent": move_intent,
        "short_term_weeks": short_term_weeks,
        "model_version": model_version,
        "add_projected_points": add_points,
        "drop_projected_points": drop_points,
        "roster_snapshot": roster,
        "evidence_snapshot": evidence,
        "issued_at": issued_at.isoformat(),
        "waiver_deadline_at": waiver_deadline_at.isoformat(),
    }
    digest = prediction_digest(digest_payload)
    existing = session.scalar(
        select(WaiverDecisionRow).where(
            WaiverDecisionRow.owner_id == owner_id,
            WaiverDecisionRow.decision_key == decision_key,
        )
    )
    if existing is not None:
        if existing.decision_digest != digest:
            raise ValueError("decision key is already bound to a different immutable snapshot")
        return existing
    if captured_at >= deadline:
        raise ValueError("waiver decision must be captured before its deadline")
    row = WaiverDecisionRow(
        id=str(uuid4()),
        owner_id=owner_id,
        decision_key=decision_key,
        league_id=league_id,
        league_configuration_hash=league_configuration_hash,
        season=season,
        week=week,
        add_player_id=add_player_id,
        drop_player_id=drop_player_id,
        waiver_priority=waiver_priority,
        move_intent=move_intent,
        short_term_weeks=short_term_weeks,
        model_version=model_version,
        add_projected_points=add_points,
        drop_projected_points=drop_points,
        roster_snapshot=roster,
        evidence_snapshot=evidence,
        decision_digest=digest,
        issued_at=issued_at,
        waiver_deadline_at=waiver_deadline_at,
    )
    try:
        with session.begin_nested():
            session.add(row)
            session.flush()
    except IntegrityError:
        concurrent = session.scalar(
            select(WaiverDecisionRow).where(
                WaiverDecisionRow.owner_id == owner_id,
                WaiverDecisionRow.decision_key == decision_key,
            )
        )
        if concurrent is None:
            raise
        if concurrent.decision_digest != digest:
            raise ValueError("decision key is already bound to a different immutable snapshot")
        return concurrent
    return row


def record_waiver_outcome(
    session: Session,
    *,
    decision_id: str,
    acquisition_status: str,
    acquisition_source: str,
    acquisition_record_id: str,
    horizon_weeks: int,
    retrieved_at: datetime,
    scored_at: datetime,
    add_actual_points: float | None = None,
    drop_actual_points: float | None = None,
    add_actual_source: str | None = None,
    drop_actual_source: str | None = None,
    add_source_record_id: str | None = None,
    drop_source_record_id: str | None = None,
) -> WaiverDecisionOutcomeRow:
    """Record acquisition and paired player value for one immutable time horizon."""
    retrieved, scored = _utc(retrieved_at), _utc(scored_at)
    if scored < retrieved:
        raise ValueError("scored_at cannot precede retrieved_at")
    if acquisition_status not in {"acquired", "not_acquired", "unknown"}:
        raise ValueError("invalid acquisition_status")
    if not acquisition_source or not acquisition_record_id:
        raise ValueError("acquisition source and record ID are required")
    if not 1 <= horizon_weeks <= 17:
        raise ValueError("horizon_weeks must be between 1 and 17")
    decision = session.get(WaiverDecisionRow, decision_id)
    if decision is None:
        raise ValueError("waiver decision does not exist")
    if retrieved < _stored_utc(decision.waiver_deadline_at):
        raise ValueError("waiver outcome cannot be retrieved before the waiver deadline")
    has_points = add_actual_points is not None or drop_actual_points is not None
    if acquisition_status == "acquired" and has_points:
        if add_actual_points is None or drop_actual_points is None:
            raise ValueError("both player actuals are required for paired value scoring")
        if not all(
            (add_actual_source, drop_actual_source, add_source_record_id, drop_source_record_id)
        ):
            raise ValueError("both player result sources and record IDs are required")
    elif has_points:
        raise ValueError("player value can only be scored after a successful acquisition")
    if session.scalar(
        select(WaiverDecisionOutcomeRow.id).where(
            WaiverDecisionOutcomeRow.decision_id == decision_id,
            WaiverDecisionOutcomeRow.horizon_weeks == horizon_weeks,
        )
    ):
        raise ValueError("waiver horizon outcome is immutable and already recorded")
    add_points = None
    if add_actual_points is not None:
        add_points = _finite(add_actual_points, "add_actual_points")
    drop_points = None
    if drop_actual_points is not None:
        drop_points = _finite(drop_actual_points, "drop_actual_points")
    row = WaiverDecisionOutcomeRow(
        id=str(uuid4()),
        decision_id=decision_id,
        acquisition_status=acquisition_status,
        acquisition_source=acquisition_source,
        acquisition_record_id=acquisition_record_id,
        horizon_weeks=horizon_weeks,
        add_actual_points=add_points,
        drop_actual_points=drop_points,
        add_actual_source=add_actual_source,
        drop_actual_source=drop_actual_source,
        add_source_record_id=add_source_record_id,
        drop_source_record_id=drop_source_record_id,
        retrieved_at=retrieved_at,
        scored_at=scored_at,
    )
    try:
        with session.begin_nested():
            session.add(row)
            session.flush()
    except IntegrityError:
        concurrent = session.scalar(
            select(WaiverDecisionOutcomeRow).where(
                WaiverDecisionOutcomeRow.decision_id == decision_id,
                WaiverDecisionOutcomeRow.horizon_weeks == horizon_weeks,
            )
        )
        if concurrent is None:
            raise
        same_outcome = (
            concurrent.acquisition_status == acquisition_status
            and concurrent.acquisition_source == acquisition_source
            and concurrent.acquisition_record_id == acquisition_record_id
            and concurrent.add_actual_points == add_points
            and concurrent.drop_actual_points == drop_points
            and concurrent.add_actual_source == add_actual_source
            and concurrent.drop_actual_source == drop_actual_source
            and concurrent.add_source_record_id == add_source_record_id
            and concurrent.drop_source_record_id == drop_source_record_id
            and _stored_utc(concurrent.retrieved_at) == retrieved
            and _stored_utc(concurrent.scored_at) == scored
        )
        if not same_outcome:
            raise ValueError(
                "waiver horizon outcome is immutable and already recorded with different evidence"
            )
        return concurrent
    return row


def waiver_accuracy_report(
    session: Session,
    *,
    owner_id: str,
    season: int,
    week: int | None = None,
    league_id: str | None = None,
    horizon_weeks: int | None = None,
) -> dict:
    """Tenant-scoped acquisition and paired add-versus-drop performance."""
    if not owner_id:
        raise ValueError("owner_id is required")
    decisions_query = select(WaiverDecisionRow).where(
        WaiverDecisionRow.owner_id == owner_id, WaiverDecisionRow.season == season
    )
    if week is not None:
        decisions_query = decisions_query.where(WaiverDecisionRow.week == week)
    if league_id is not None:
        decisions_query = decisions_query.where(WaiverDecisionRow.league_id == league_id)
    decisions = session.scalars(decisions_query).all()
    decision_ids = [item.id for item in decisions]
    if not decision_ids:
        return {
            "owner_id": owner_id,
            "season": season,
            "week": week,
            "league_id": league_id,
            "horizon_weeks": horizon_weeks,
            "decisions": 0,
            "acquired": 0,
            "not_acquired": 0,
            "unknown": 0,
            "acquisition_rate": None,
            "scored_outcomes": 0,
            "add_wins": 0,
            "drop_wins": 0,
            "ties": 0,
            "average_points_delta": None,
            "total_points_delta": None,
            "calibration_sample_size": 0,
            "mean_predicted_add_win_probability": None,
            "observed_add_win_rate": None,
            "brier_score": None,
            "calibration_note": (
                "Descriptive only; interpret with sample size and horizon. "
                "No calibration claim is made from small samples."
            ),
        }
    outcomes_query = select(WaiverDecisionOutcomeRow).where(
        WaiverDecisionOutcomeRow.decision_id.in_(decision_ids)
    )
    if horizon_weeks is not None:
        outcomes_query = outcomes_query.where(
            WaiverDecisionOutcomeRow.horizon_weeks == horizon_weeks
        )
    outcomes = session.scalars(outcomes_query).all()
    acquisition_horizon = horizon_weeks if horizon_weeks is not None else 1
    statuses = {
        item.id: item.acquisition_status
        for item in session.scalars(
            select(WaiverDecisionOutcomeRow).where(
                WaiverDecisionOutcomeRow.decision_id.in_(decision_ids),
                WaiverDecisionOutcomeRow.horizon_weeks == acquisition_horizon,
            )
        ).all()
    }
    acquired = sum(value == "acquired" for value in statuses.values())
    not_acquired = sum(value == "not_acquired" for value in statuses.values())
    unknown = sum(value == "unknown" for value in statuses.values())
    decision_by_id = {item.id: item for item in decisions}
    deltas = []
    calibration_pairs = []
    for row in outcomes:
        if row.add_actual_points is None or row.drop_actual_points is None:
            continue
        delta = row.add_actual_points - row.drop_actual_points
        deltas.append(delta)
        decision = decision_by_id.get(row.decision_id)
        if decision is None:
            continue
        optimizer_result = decision.evidence_snapshot.get("optimizer_result", {})
        probability_key = (
            "probability_add_outscores_drop_short_term"
            if row.horizon_weeks == decision.short_term_weeks
            else "probability_add_outscores_drop_over_horizon"
        )
        probability = optimizer_result.get(probability_key)
        if isinstance(probability, bool) or not isinstance(probability, (int, float)):
            continue
        probability = float(probability)
        if not math.isfinite(probability) or not 0.0 <= probability <= 1.0:
            continue
        calibration_pairs.append((probability, 1.0 if delta > 0 else 0.0))
    brier_score = (
        sum((probability - outcome) ** 2 for probability, outcome in calibration_pairs)
        / len(calibration_pairs)
        if calibration_pairs
        else None
    )
    return {
        "owner_id": owner_id,
        "season": season,
        "week": week,
        "league_id": league_id,
        "horizon_weeks": horizon_weeks,
        "decisions": len(decisions),
        "acquired": acquired,
        "not_acquired": not_acquired,
        "unknown": unknown,
        "acquisition_rate": acquired / len(statuses) if statuses else None,
        "scored_outcomes": len(deltas),
        "add_wins": sum(value > 0 for value in deltas),
        "drop_wins": sum(value < 0 for value in deltas),
        "ties": sum(value == 0 for value in deltas),
        "average_points_delta": sum(deltas) / len(deltas) if deltas else None,
        "total_points_delta": sum(deltas) if deltas else None,
        "calibration_sample_size": len(calibration_pairs),
        "mean_predicted_add_win_probability": (
            sum(probability for probability, _ in calibration_pairs) / len(calibration_pairs)
            if calibration_pairs
            else None
        ),
        "observed_add_win_rate": (
            sum(outcome for _, outcome in calibration_pairs) / len(calibration_pairs)
            if calibration_pairs
            else None
        ),
        "brier_score": brier_score,
        "calibration_note": (
            "Descriptive only; interpret with sample size and horizon. "
            "No calibration claim is made from small samples."
        ),
    }
