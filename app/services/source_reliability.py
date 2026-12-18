"""Outcome-based source and analyst reliability scorecards."""
from __future__ import annotations
from dataclasses import dataclass
from datetime import UTC, datetime
from math import isfinite, log
from statistics import fmean
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.db.models import SourceClaimRow, SourceForecastEvaluationRow

MINIMUM_SCORECARD_SAMPLE = 20

@dataclass(frozen=True)
class ReliabilityScorecard:
    status: str
    sample_size: int
    accuracy: float | None
    brier_score: float | None
    log_loss: float | None
    calibration_error: float | None
    baseline_brier_score: float | None
    brier_improvement: float | None
    note: str

def horizon_bucket(published_at: datetime, target_at: datetime) -> str:
    if published_at.tzinfo is None or target_at.tzinfo is None:
        raise ValueError("forecast horizon timestamps must be timezone-aware")
    days = (target_at.astimezone(UTC) - published_at.astimezone(UTC)).total_seconds() / 86400
    if days < 0:
        raise ValueError("target_at cannot precede forecast publication")
    if days <= 1: return "0-1d"
    if days <= 7: return "2-7d"
    if days <= 30: return "8-30d"
    return "31d+"

def score_reliability(probabilities, outcomes, *, baseline_probabilities=None, minimum_sample=MINIMUM_SCORECARD_SAMPLE):
    if minimum_sample < 1: raise ValueError("minimum_sample must be positive")
    if len(probabilities) != len(outcomes): raise ValueError("probabilities and outcomes must have equal lengths")
    if baseline_probabilities is not None and len(baseline_probabilities) != len(outcomes):
        raise ValueError("baseline probabilities must align with outcomes")
    if any(not isinstance(p, (int, float)) or isinstance(p, bool) or not isfinite(p) or not 0 <= p <= 1 for p in probabilities):
        raise ValueError("probabilities must be finite numbers between 0 and 1")
    if baseline_probabilities is not None and any(p is not None and (not isinstance(p, (int, float)) or isinstance(p, bool) or not isfinite(p) or not 0 <= p <= 1) for p in baseline_probabilities):
        raise ValueError("baseline probabilities must be finite numbers between 0 and 1")
    n = len(outcomes)
    if not n:
        return ReliabilityScorecard("insufficient_sample", 0, None, None, None, None, None, None, "No resolved forecasts in this segment.")
    brier = fmean((p - int(y)) ** 2 for p, y in zip(probabilities, outcomes))
    accuracy = fmean(float((p >= 0.5) == bool(y)) for p, y in zip(probabilities, outcomes))
    eps = 1e-15
    log_loss = fmean(-(int(y) * log(max(p, eps)) + (1-int(y)) * log(max(1-p, eps))) for p, y in zip(probabilities, outcomes))
    bins = [[] for _ in range(10)]
    for p, y in zip(probabilities, outcomes): bins[min(int(p*10), 9)].append((p, bool(y)))
    calibration_error = sum(len(bucket)/n * abs(fmean(p for p,_ in bucket)-fmean(float(y) for _,y in bucket)) for bucket in bins if bucket)
    paired = [(p, y, bp) for p, y, bp in zip(probabilities, outcomes, baseline_probabilities or [None]*n) if bp is not None]
    baseline_brier = fmean((bp-int(y))**2 for _,y,bp in paired) if paired else None
    paired_source_brier = fmean((p-int(y))**2 for p,y,_ in paired) if paired else None
    improvement = baseline_brier - paired_source_brier if paired else None
    measured = n >= minimum_sample
    note = ("Measured segment; lower Brier, log loss, and calibration error are better. Compare like-for-like categories and horizons." if measured else f"Need at least {minimum_sample} resolved forecasts; do not assign a reliability rating.")
    return ReliabilityScorecard("measured" if measured else "insufficient_sample", n, accuracy, brier, log_loss, calibration_error, baseline_brier, improvement, note)

def record_forecast_outcome(session: Session, *, claim_id: str, actual_outcome: bool, target_at: datetime, resolved_at: datetime, outcome_definition_version: str, baseline_probability: float | None = None) -> SourceForecastEvaluationRow:
    claim = session.get(SourceClaimRow, claim_id)
    if claim is None: raise ValueError("forecast claim does not exist")
    if claim.forecast_probability is None: raise ValueError("claim has no locked forecast probability")
    if not outcome_definition_version.strip(): raise ValueError("outcome definition version is required")
    if baseline_probability is not None and (isinstance(baseline_probability, bool) or not isfinite(baseline_probability) or not 0 <= baseline_probability <= 1):
        raise ValueError("baseline probability must be finite and between 0 and 1")
    for value, field in ((target_at, "target_at"), (resolved_at, "resolved_at")):
        if value.tzinfo is None or value.utcoffset() is None: raise ValueError(f"{field} must be timezone-aware")
    target, resolved = target_at.astimezone(UTC), resolved_at.astimezone(UTC)
    if resolved < target: raise ValueError("outcome cannot be resolved before its target time")
    if resolved < claim.published_at: raise ValueError("outcome cannot resolve before forecast publication")
    existing = session.scalar(select(SourceForecastEvaluationRow).where(SourceForecastEvaluationRow.claim_id == claim_id))
    expected = (bool(actual_outcome), target, resolved, outcome_definition_version, baseline_probability)
    if existing is not None:
        observed = (existing.actual_outcome, existing.target_at, existing.resolved_at, existing.outcome_definition_version, existing.baseline_probability)
        if observed != expected: raise ValueError("forecast outcome already recorded with different data")
        return existing
    category = str(claim.metadata_json.get("intake_category") or claim.claim_type).strip().lower()
    row = SourceForecastEvaluationRow(claim_id=claim.id, source_key=claim.source_key, publisher_name=claim.publisher_name, author_name=claim.author_name, category=category, horizon_bucket=horizon_bucket(claim.published_at, target), forecast_probability=float(claim.forecast_probability), baseline_probability=baseline_probability, actual_outcome=bool(actual_outcome), outcome_definition_version=outcome_definition_version.strip(), target_at=target, resolved_at=resolved)
    session.add(row)
    session.flush()
    return row

def build_source_scorecard(session: Session, *, category: str, horizon: str, source_key: str | None = None, author_name: str | None = None, minimum_sample: int = MINIMUM_SCORECARD_SAMPLE) -> ReliabilityScorecard:
    if not source_key and not author_name: raise ValueError("scorecard must be scoped to a source or analyst")
    query = select(SourceForecastEvaluationRow).where(SourceForecastEvaluationRow.category == category.strip().lower(), SourceForecastEvaluationRow.horizon_bucket == horizon)
    if source_key: query = query.where(SourceForecastEvaluationRow.source_key == source_key.strip().lower())
    if author_name: query = query.where(SourceForecastEvaluationRow.author_name == author_name.strip())
    rows = list(session.scalars(query.order_by(SourceForecastEvaluationRow.resolved_at)).all())
    return score_reliability([r.forecast_probability for r in rows], [r.actual_outcome for r in rows], baseline_probabilities=[r.baseline_probability for r in rows], minimum_sample=minimum_sample)
