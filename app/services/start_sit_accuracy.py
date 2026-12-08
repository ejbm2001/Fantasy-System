"""Capture, score and report immutable start/sit counterfactual decisions."""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping
from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.models import PlayerCrosswalkRow
from app.db.predictions import StartSitDecisionOutcomeRow, StartSitDecisionRow
from app.integrations.nflverse_results import WeeklyPlayerResult
from app.services.prediction_ledger import prediction_digest


def _require_aware(value: datetime, field: str) -> None:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{field} must include a timezone")


def _utc(value: datetime) -> datetime:
    """Normalize SQLite-loaded naive UTC values and aware timestamps for comparison."""
    if value.tzinfo is None or value.utcoffset() is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _finite(value: float, field: str) -> float:
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"{field} must be finite")
    return number


def record_start_sit_decision(
    session: Session,
    *,
    owner_id: str,
    decision_key: str,
    league_id: str,
    league_configuration_hash: str,
    league_truth_verified: bool,
    season: int,
    week: int,
    lineup_slot: str,
    scoring_format: str,
    recommended_player_id: str,
    alternative_player_id: str,
    recommended_projected_points: float,
    alternative_projected_points: float,
    model_version: str,
    roster_snapshot: Mapping,
    evidence_snapshot: Mapping,
    issued_at: datetime,
    lock_at: datetime,
    recommended_kickoff_at: datetime,
    alternative_kickoff_at: datetime,
    now: datetime | None = None,
    season_type: str = "REG",
    recommended_position: str | None = None,
    alternative_position: str | None = None,
    recommended_eligibility_verified: bool = False,
    alternative_eligibility_verified: bool = False,
    confidence: float | None = None,
) -> StartSitDecisionRow:
    """Persist the recommendation and one eligible alternative before either kickoff."""
    captured_at = now or datetime.now(UTC)
    _require_aware(captured_at, "now")
    for field, value in (
        ("issued_at", issued_at),
        ("lock_at", lock_at),
        ("recommended_kickoff_at", recommended_kickoff_at),
        ("alternative_kickoff_at", alternative_kickoff_at),
    ):
        _require_aware(value, field)
    if not owner_id or not decision_key or not league_id or not model_version:
        raise ValueError("owner, decision key, league and model version are required")
    if len(league_configuration_hash) != 64 or any(
        character not in "0123456789abcdef" for character in league_configuration_hash.lower()
    ):
        raise ValueError("league configuration hash must be a 64-character SHA-256 digest")
    if not league_truth_verified:
        raise ValueError("start/sit decisions require verified league configuration truth")
    if not recommended_eligibility_verified or not alternative_eligibility_verified:
        raise ValueError("both players must be verified eligible for the lineup slot")
    if not lineup_slot or not recommended_player_id or not alternative_player_id:
        raise ValueError("lineup slot and both player IDs are required")
    if recommended_player_id == alternative_player_id:
        raise ValueError("recommended and alternative players must be different")
    season_type = season_type.upper()
    if season_type not in {"REG", "POST"}:
        raise ValueError("season_type must be REG or POST")
    if _utc(issued_at) > _utc(captured_at):
        raise ValueError("decision issue time cannot be in the future")
    if _utc(captured_at) >= _utc(lock_at):
        raise ValueError("start/sit decision must be captured before lineup lock")
    if not _utc(issued_at) < _utc(lock_at):
        raise ValueError("decision must be issued before its lineup lock")
    if not (
        _utc(lock_at) <= _utc(recommended_kickoff_at)
        and _utc(lock_at) <= _utc(alternative_kickoff_at)
    ):
        raise ValueError("lineup lock must be no later than either player's kickoff")
    recommended_points = _finite(recommended_projected_points, "recommended_projected_points")
    alternative_points = _finite(alternative_projected_points, "alternative_projected_points")
    confidence_value = None if confidence is None else _finite(confidence, "confidence")
    if confidence_value is not None and not 0 <= confidence_value <= 1:
        raise ValueError("confidence must be between 0 and 1")

    scoring_format = scoring_format.lower()
    roster = dict(roster_snapshot)
    evidence = dict(evidence_snapshot)
    digest = prediction_digest(
        {
            "owner_id": owner_id,
            "decision_key": decision_key,
            "league_id": league_id,
            "league_configuration_hash": league_configuration_hash,
            "league_truth_verified": league_truth_verified,
            "season": season,
            "week": week,
            "season_type": season_type,
            "lineup_slot": lineup_slot,
            "scoring_format": scoring_format,
            "recommended_player_id": recommended_player_id,
            "alternative_player_id": alternative_player_id,
            "recommended_eligibility_verified": recommended_eligibility_verified,
            "alternative_eligibility_verified": alternative_eligibility_verified,
            "recommended_projected_points": recommended_points,
            "alternative_projected_points": alternative_points,
            "confidence": confidence_value,
            "model_version": model_version,
            "roster_snapshot": roster,
            "evidence_snapshot": evidence,
            "issued_at": issued_at.isoformat(),
            "lock_at": lock_at.isoformat(),
            "recommended_kickoff_at": recommended_kickoff_at.isoformat(),
            "alternative_kickoff_at": alternative_kickoff_at.isoformat(),
        }
    )
    existing = session.scalar(
        select(StartSitDecisionRow).where(
            StartSitDecisionRow.owner_id == owner_id,
            StartSitDecisionRow.decision_key == decision_key,
        )
    )
    if existing is not None:
        if existing.decision_digest != digest:
            raise ValueError("decision key is already bound to a different immutable snapshot")
        return existing

    row = StartSitDecisionRow(
        id=str(uuid4()),
        owner_id=owner_id,
        decision_key=decision_key,
        league_id=league_id,
        league_configuration_hash=league_configuration_hash,
        league_truth_verified=league_truth_verified,
        season=season,
        week=week,
        season_type=season_type,
        lineup_slot=lineup_slot.upper(),
        scoring_format=scoring_format,
        recommended_player_id=recommended_player_id,
        alternative_player_id=alternative_player_id,
        recommended_position=recommended_position.upper() if recommended_position else None,
        alternative_position=alternative_position.upper() if alternative_position else None,
        recommended_eligibility_verified=recommended_eligibility_verified,
        alternative_eligibility_verified=alternative_eligibility_verified,
        recommended_projected_points=recommended_points,
        alternative_projected_points=alternative_points,
        confidence=confidence_value,
        model_version=model_version,
        roster_snapshot=roster,
        evidence_snapshot=evidence,
        decision_digest=digest,
        issued_at=issued_at,
        lock_at=lock_at,
        recommended_kickoff_at=recommended_kickoff_at,
        alternative_kickoff_at=alternative_kickoff_at,
    )
    try:
        with session.begin_nested():
            session.add(row)
            session.flush()
    except IntegrityError:
        concurrent = session.scalar(
            select(StartSitDecisionRow).where(
                StartSitDecisionRow.owner_id == owner_id,
                StartSitDecisionRow.decision_key == decision_key,
            )
        )
        if concurrent is None:
            raise
        if concurrent.decision_digest != digest:
            raise ValueError(
                "decision key is already bound to a different immutable snapshot"
            )
        return concurrent
    return row


def record_start_sit_outcome(
    session: Session,
    *,
    decision_id: str,
    recommended_actual_points: float,
    alternative_actual_points: float,
    recommended_actual_source: str,
    alternative_actual_source: str,
    recommended_source_record_id: str,
    alternative_source_record_id: str,
    recommended_retrieved_at: datetime,
    alternative_retrieved_at: datetime,
    scored_at: datetime,
) -> StartSitDecisionOutcomeRow:
    """Attach paired, source-attributed actuals once both players' games are final."""
    for field, value in (
        ("recommended_retrieved_at", recommended_retrieved_at),
        ("alternative_retrieved_at", alternative_retrieved_at),
        ("scored_at", scored_at),
    ):
        _require_aware(value, field)
    decision = session.get(StartSitDecisionRow, decision_id)
    if decision is None:
        raise ValueError("start/sit decision does not exist")
    if _utc(recommended_retrieved_at) < _utc(decision.recommended_kickoff_at):
        raise ValueError("recommended player's result cannot precede kickoff")
    if _utc(alternative_retrieved_at) < _utc(decision.alternative_kickoff_at):
        raise ValueError("alternative player's result cannot precede kickoff")
    latest_retrieval = max(_utc(recommended_retrieved_at), _utc(alternative_retrieved_at))
    if _utc(scored_at) < latest_retrieval:
        raise ValueError("scored_at cannot precede either result retrieval")
    if not all(
        (
            recommended_actual_source,
            alternative_actual_source,
            recommended_source_record_id,
            alternative_source_record_id,
        )
    ):
        raise ValueError("both actual sources and source record IDs are required")
    if session.scalar(
        select(StartSitDecisionOutcomeRow.id).where(
            StartSitDecisionOutcomeRow.decision_id == decision_id
        )
    ):
        raise ValueError("start/sit decision already has an immutable outcome")
    row = StartSitDecisionOutcomeRow(
        id=str(uuid4()),
        decision_id=decision_id,
        recommended_actual_points=_finite(recommended_actual_points, "recommended_actual_points"),
        alternative_actual_points=_finite(alternative_actual_points, "alternative_actual_points"),
        recommended_actual_source=recommended_actual_source,
        alternative_actual_source=alternative_actual_source,
        recommended_source_record_id=recommended_source_record_id,
        alternative_source_record_id=alternative_source_record_id,
        recommended_retrieved_at=recommended_retrieved_at,
        alternative_retrieved_at=alternative_retrieved_at,
        scored_at=scored_at,
    )
    session.add(row)
    session.flush()
    return row


def _same_outcome(
    outcome: StartSitDecisionOutcomeRow,
    recommended: WeeklyPlayerResult,
    alternative: WeeklyPlayerResult,
) -> bool:
    return (
        outcome.recommended_actual_points == recommended.fantasy_points_ppr
        and outcome.alternative_actual_points == alternative.fantasy_points_ppr
        and outcome.recommended_actual_source == recommended.source
        and outcome.alternative_actual_source == alternative.source
        and outcome.recommended_source_record_id == recommended.source_record_id
        and outcome.alternative_source_record_id == alternative.source_record_id
    )


def score_finalized_start_sit_decisions(
    session: Session,
    results: Iterable[WeeklyPlayerResult],
    *,
    owner_id: str,
    confirmed_final: bool,
    scored_at: datetime | None = None,
) -> int:
    """Score decisions only when verified PPR results exist for both compared players."""
    if not owner_id:
        raise ValueError("owner_id is required")
    if not confirmed_final:
        raise ValueError("weekly results must be explicitly confirmed final before scoring")
    scoring_time = scored_at or datetime.now(UTC)
    _require_aware(scoring_time, "scored_at")
    result_rows = list(results)
    provider_ids = {result.player_id for result in result_rows}
    if not provider_ids:
        return 0
    crosswalk_rows = session.scalars(
        select(PlayerCrosswalkRow).where(
            PlayerCrosswalkRow.provider == "nflverse",
            PlayerCrosswalkRow.provider_player_id.in_(provider_ids),
        )
    ).all()
    canonical_by_provider = {
        row.provider_player_id: row.canonical_player_id for row in crosswalk_rows
    }
    actuals: dict[tuple[int, int, str, str], WeeklyPlayerResult] = {}
    for result in result_rows:
        canonical_id = canonical_by_provider.get(result.player_id)
        if canonical_id is None:
            continue
        key = (result.season, result.week, result.season_type.upper(), canonical_id)
        if key in actuals:
            raise ValueError("duplicate provider results resolve to the same canonical player")
        actuals[key] = result

    decisions = session.scalars(
        select(StartSitDecisionRow).where(
            StartSitDecisionRow.owner_id == owner_id,
            StartSitDecisionRow.scoring_format == "ppr",
        )
    ).all()
    count = 0
    for decision in decisions:
        recommended = actuals.get(
            (
                decision.season,
                decision.week,
                decision.season_type,
                decision.recommended_player_id,
            )
        )
        alternative = actuals.get(
            (
                decision.season,
                decision.week,
                decision.season_type,
                decision.alternative_player_id,
            )
        )
        if recommended is None or alternative is None:
            continue
        existing = session.scalar(
            select(StartSitDecisionOutcomeRow).where(
                StartSitDecisionOutcomeRow.decision_id == decision.id
            )
        )
        if existing is not None:
            if not _same_outcome(existing, recommended, alternative):
                raise ValueError("conflicting finalized result for immutable start/sit outcome")
            continue
        try:
            with session.begin_nested():
                record_start_sit_outcome(
                    session,
                    decision_id=decision.id,
                    recommended_actual_points=recommended.fantasy_points_ppr,
                    alternative_actual_points=alternative.fantasy_points_ppr,
                    recommended_actual_source=recommended.source,
                    alternative_actual_source=alternative.source,
                    recommended_source_record_id=recommended.source_record_id,
                    alternative_source_record_id=alternative.source_record_id,
                    recommended_retrieved_at=recommended.retrieved_at,
                    alternative_retrieved_at=alternative.retrieved_at,
                    scored_at=scoring_time,
                )
        except IntegrityError:
            concurrent = session.scalar(
                select(StartSitDecisionOutcomeRow).where(
                    StartSitDecisionOutcomeRow.decision_id == decision.id
                )
            )
            if concurrent is None or not _same_outcome(concurrent, recommended, alternative):
                raise
            continue
        count += 1
    return count


def start_sit_accuracy_report(
    session: Session,
    *,
    owner_id: str,
    season: int,
    week: int | None = None,
    season_type: str = "REG",
    league_id: str | None = None,
) -> dict:
    """Report whether the recommendation outscored its recorded eligible alternative."""
    season_type = season_type.upper()
    if season_type not in {"REG", "POST"}:
        raise ValueError("season_type must be REG or POST")
    if not owner_id:
        raise ValueError("owner_id is required")
    statement = (
        select(StartSitDecisionRow, StartSitDecisionOutcomeRow)
        .join(
            StartSitDecisionOutcomeRow,
            StartSitDecisionOutcomeRow.decision_id == StartSitDecisionRow.id,
        )
        .where(
            StartSitDecisionRow.owner_id == owner_id,
            StartSitDecisionRow.season == season,
            StartSitDecisionRow.season_type == season_type,
            StartSitDecisionRow.scoring_format == "ppr",
        )
    )
    if week is not None:
        statement = statement.where(StartSitDecisionRow.week == week)
    if league_id is not None:
        statement = statement.where(StartSitDecisionRow.league_id == league_id)
    rows = session.execute(statement).all()
    deltas = [
        outcome.recommended_actual_points - outcome.alternative_actual_points for _, outcome in rows
    ]
    wins = sum(delta > 0 for delta in deltas)
    losses = sum(delta < 0 for delta in deltas)
    ties = sum(delta == 0 for delta in deltas)
    count = len(deltas)
    decisive = wins + losses
    return {
        "owner_id": owner_id,
        "season": season,
        "week": week,
        "season_type": season_type,
        "league_id": league_id,
        "scored_decisions": count,
        "recommendation_wins": wins,
        "recommendation_losses": losses,
        "ties": ties,
        "decision_win_rate": wins / count if count else None,
        "decisive_win_rate": wins / decisive if decisive else None,
        "average_points_delta": sum(deltas) / count if count else None,
        "total_points_delta": sum(deltas) if count else None,
    }
