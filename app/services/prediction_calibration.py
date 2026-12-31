"""Tenant-scoped calibration diagnostics over the durable PPR prediction ledger."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.services.platform_projection_benchmark import platform_projection_comparison_report

from app.db.predictions import PredictionOutcomeRow, PredictionRow
from dna.calibration import ForecastRecord, OutcomeObservation, build_calibration_report


def _utc_iso(value: datetime) -> str:
    """Normalize timezone-aware or SQLite-loaded UTC timestamps to ISO UTC."""
    if value.tzinfo is None or value.utcoffset() is None:
        value = value.replace(tzinfo=UTC)
    else:
        value = value.astimezone(UTC)
    return value.isoformat()


def prediction_calibration_report(
    session: Session,
    *,
    owner_id: str,
    season: int,
    week: int | None = None,
    season_type: str = "REG",
    league_id: str | None = None,
    position: str | None = None,
    model_version: str | None = None,
    as_of: datetime | None = None,
) -> dict:
    """Score persisted PPR projection forecasts against their sourced outcomes.

    The authenticated owner is always part of the query. Binary probabilities are
    deliberately not inferred from the existing confidence field.
    """
    if not owner_id:
        raise ValueError("owner_id is required")
    season_type = season_type.upper()
    if season_type not in {"REG", "POST"}:
        raise ValueError("season_type must be REG or POST")
    report_time = as_of or datetime.now(UTC)
    if report_time.tzinfo is None or report_time.utcoffset() is None:
        raise ValueError("as_of must include a timezone")

    statement = (
        select(PredictionRow, PredictionOutcomeRow)
        .outerjoin(PredictionOutcomeRow, PredictionOutcomeRow.prediction_id == PredictionRow.id)
        .where(
            PredictionRow.owner_id == owner_id,
            PredictionRow.season == season,
            PredictionRow.season_type == season_type,
            PredictionRow.prediction_type == "projection",
            PredictionRow.subject_type == "player",
            PredictionRow.scoring_format == "ppr",
        )
    )
    if week is not None:
        statement = statement.where(PredictionRow.week == week)
    if league_id is not None:
        statement = statement.where(PredictionRow.league_id == league_id)
    if position is not None:
        statement = statement.where(PredictionRow.position == position.upper())
    if model_version is not None:
        statement = statement.where(PredictionRow.model_version == model_version)

    rows = session.execute(statement).all()
    platform_statement = (
        select(PredictionRow, PredictionOutcomeRow)
        .outerjoin(PredictionOutcomeRow, PredictionOutcomeRow.prediction_id == PredictionRow.id)
        .where(
            PredictionRow.owner_id == owner_id,
            PredictionRow.season == season,
            PredictionRow.season_type == season_type,
            PredictionRow.prediction_type == "projection",
            PredictionRow.subject_type == "player",
            PredictionRow.scoring_format.in_(("ppr", "half_ppr", "non_ppr", "custom")),
        )
    )
    if week is not None:
        platform_statement = platform_statement.where(PredictionRow.week == week)
    if league_id is not None:
        platform_statement = platform_statement.where(PredictionRow.league_id == league_id)
    if position is not None:
        platform_statement = platform_statement.where(PredictionRow.position == position.upper())
    if model_version is not None:
        platform_statement = platform_statement.where(PredictionRow.model_version == model_version)
    platform_rows = session.execute(platform_statement).all()
    forecasts = []
    outcomes = []
    versions: dict[str, list[tuple[float, float]]] = {}
    for prediction, outcome in rows:
        forecasts.append(
            ForecastRecord(
                forecast_id=prediction.id,
                issued_at=_utc_iso(prediction.issued_at),
                subject_id=prediction.subject_id,
                subject_name=prediction.subject_id,
                category=prediction.prediction_type,
                forecast_kind="numeric",
                event_description=(
                    f"{prediction.season} {prediction.season_type} week {prediction.week} "
                    "PPR fantasy-points projection"
                ),
                predicted_value=prediction.predicted_value,
                unit="fantasy_points_ppr",
                decision_id=prediction.id,
                model_version=prediction.model_version,
                evidence_snapshot_id=prediction.prediction_digest,
            )
        )
        if outcome is None:
            continue
        outcomes.append(
            OutcomeObservation(
                outcome_id=outcome.id,
                forecast_id=prediction.id,
                observed_at=_utc_iso(outcome.retrieved_at),
                status="verified",
                source=f"{outcome.actual_source}:{outcome.source_record_id}",
                actual_value=outcome.actual_value,
                unit="fantasy_points_ppr",
            )
        )
        versions.setdefault(prediction.model_version, []).append(
            (float(prediction.predicted_value), float(outcome.actual_value))
        )

    report = build_calibration_report(
        tuple(forecasts),
        tuple(outcomes),
        as_of=_utc_iso(report_time),
    )
    report.update(
        {
            "platform_comparison": platform_projection_comparison_report(platform_rows),
            "owner_id": owner_id,
            "season": season,
            "week": week,
            "season_type": season_type,
            "league_id": league_id,
            "position": position.upper() if position else None,
            "model_version_filter": model_version,
            "source": "durable_prediction_ledger",
            "calibration_status": "diagnostic_only",
            "probability_calibration_status": "not_available_no_stored_event_probabilities",
            "by_model_version": {
                version: {
                    "count": len(pairs),
                    "mae": sum(abs(predicted - actual) for predicted, actual in pairs)
                    / len(pairs),
                    "mean_error": sum(predicted - actual for predicted, actual in pairs)
                    / len(pairs),
                }
                for version, pairs in sorted(versions.items())
            },
            "limitations": report["limitations"]
            + [
                "Only persisted PPR player projections with a recorded sourced outcome are included.",
                "The existing confidence field is not interpreted as an event probability.",
                "Diagnostics do not change projections, confidence, provider weights or recommendations.",
            ],
        }
    )
    return report
