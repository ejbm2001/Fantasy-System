"""Append-only forecast adjudication and uncertainty-aware source scorecards."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from math import isfinite, log, sqrt
from statistics import fmean, NormalDist
from urllib.parse import urlsplit

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import (
    ForecastAdjudicationEventRow,
    SourceClaimRow,
    SourceForecastEvaluationRow,
)

MINIMUM_SCORECARD_SAMPLE = 20
ADJUDICATION_STATUSES = {"pending", "provisional", "resolved", "disputed", "overturned"}
_ALLOWED_TRANSITIONS = {
    None: {"pending", "provisional", "resolved"},
    "pending": {"provisional", "resolved", "disputed"},
    "provisional": {"resolved", "disputed"},
    "resolved": {"disputed"},
    "disputed": {"resolved", "overturned"},
    "overturned": {"resolved"},
}


@dataclass(frozen=True)
class CalibrationBin:
    lower_bound: float
    upper_bound: float
    sample_size: int
    mean_probability: float
    observed_rate: float
    observed_rate_ci_lower: float
    observed_rate_ci_upper: float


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
    accuracy_ci_lower: float | None
    accuracy_ci_upper: float | None
    calibration_bins: tuple[CalibrationBin, ...]
    excluded_pending: int = 0
    excluded_provisional: int = 0
    excluded_disputed: int = 0
    excluded_overturned: int = 0


def horizon_bucket(published_at: datetime, target_at: datetime) -> str:
    if published_at.tzinfo is None or target_at.tzinfo is None:
        raise ValueError("forecast horizon timestamps must be timezone-aware")
    days = (target_at.astimezone(UTC) - published_at.astimezone(UTC)).total_seconds() / 86400
    if days < 0:
        raise ValueError("target_at cannot precede forecast publication")
    if days <= 1:
        return "0-1d"
    if days <= 7:
        return "2-7d"
    if days <= 30:
        return "8-30d"
    return "31d+"


def _wilson_interval(successes: int, total: int, confidence: float = 0.95) -> tuple[float, float]:
    if total == 0:
        return (0.0, 1.0)
    z = NormalDist().inv_cdf(0.5 + confidence / 2)
    p = successes / total
    denominator = 1 + z * z / total
    center = (p + z * z / (2 * total)) / denominator
    margin = z * sqrt((p * (1 - p) / total) + z * z / (4 * total * total)) / denominator
    return (max(0.0, center - margin), min(1.0, center + margin))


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
    published_at = claim.published_at
    # SQLite drops timezone metadata on persistence; all stored claim timestamps
    # were validated as aware at intake, so restore UTC when reading them back.
    if published_at.tzinfo is None or published_at.utcoffset() is None:
        published_at = published_at.replace(tzinfo=UTC)
    row = SourceForecastEvaluationRow(claim_id=claim.id, source_key=claim.source_key, publisher_name=claim.publisher_name, author_name=claim.author_name, category=category, horizon_bucket=horizon_bucket(published_at, target), forecast_probability=float(claim.forecast_probability), baseline_probability=baseline_probability, actual_outcome=bool(actual_outcome), outcome_definition_version=outcome_definition_version.strip(), target_at=target, resolved_at=resolved)
    session.add(row)
    session.flush()
    return row


def score_reliability(probabilities, outcomes, *, baseline_probabilities=None, minimum_sample=MINIMUM_SCORECARD_SAMPLE):
    if minimum_sample < 1:
        raise ValueError("minimum_sample must be positive")
    if len(probabilities) != len(outcomes):
        raise ValueError("probabilities and outcomes must have equal lengths")
    if baseline_probabilities is not None and len(baseline_probabilities) != len(outcomes):
        raise ValueError("baseline probabilities must align with outcomes")
    if any(not isinstance(p, (int, float)) or isinstance(p, bool) or not isfinite(p) or not 0 <= p <= 1 for p in probabilities):
        raise ValueError("probabilities must be finite numbers between 0 and 1")
    if any(not isinstance(y, bool) for y in outcomes):
        raise ValueError("outcomes must be booleans")
    if baseline_probabilities is not None and any(
        p is not None and (not isinstance(p, (int, float)) or isinstance(p, bool) or not isfinite(p) or not 0 <= p <= 1)
        for p in baseline_probabilities
    ):
        raise ValueError("baseline probabilities must be finite numbers between 0 and 1")
    n = len(outcomes)
    if not n:
        return ReliabilityScorecard("insufficient_sample", 0, None, None, None, None, None, None,
            "No eligible resolved forecasts in this segment.", None, None, ())
    brier = fmean((p - int(y)) ** 2 for p, y in zip(probabilities, outcomes))
    correct = sum((p >= 0.5) == y for p, y in zip(probabilities, outcomes))
    accuracy = correct / n
    eps = 1e-15
    loss = fmean(-(int(y) * log(max(p, eps)) + (1-int(y)) * log(max(1-p, eps))) for p, y in zip(probabilities, outcomes))
    bins = [[] for _ in range(10)]
    for p, y in zip(probabilities, outcomes):
        bins[min(int(p * 10), 9)].append((p, y))
    calibration_error = sum(
        len(bucket) / n * abs(fmean(p for p, _ in bucket) - fmean(float(y) for _, y in bucket))
        for bucket in bins if bucket
    )
    calibration_bins = []
    for index, bucket in enumerate(bins):
        if not bucket:
            continue
        observed = sum(y for _, y in bucket)
        low, high = _wilson_interval(observed, len(bucket))
        calibration_bins.append(CalibrationBin(index / 10, (index + 1) / 10, len(bucket),
            fmean(p for p, _ in bucket), observed / len(bucket), low, high))
    paired = [(p, y, bp) for p, y, bp in zip(probabilities, outcomes, baseline_probabilities or [None] * n) if bp is not None]
    baseline_brier = fmean((bp-int(y))**2 for _, y, bp in paired) if paired else None
    paired_source_brier = fmean((p-int(y))**2 for p, y, _ in paired) if paired else None
    improvement = baseline_brier - paired_source_brier if paired else None
    measured = n >= minimum_sample
    note = (
        "Measured segment. Accuracy interval is 95% Wilson; calibration-bin intervals are 95% Wilson. "
        "Lower Brier, log loss, and calibration error are better. Compare like-for-like categories and horizons; "
        "treat many simultaneous segment comparisons as exploratory, not proof of superiority."
        if measured else f"Need at least {minimum_sample} eligible resolved forecasts; do not assign a reliability rating."
    )
    return ReliabilityScorecard("measured" if measured else "insufficient_sample", n, accuracy, brier, loss,
        calibration_error, baseline_brier, improvement, note, *_wilson_interval(correct, n), tuple(calibration_bins))


def _latest_event(session: Session, claim_id: str):
    return session.scalar(
        select(ForecastAdjudicationEventRow)
        .where(ForecastAdjudicationEventRow.claim_id == claim_id)
        .order_by(ForecastAdjudicationEventRow.recorded_at.desc(), ForecastAdjudicationEventRow.id.desc())
        .limit(1)
    )


def record_adjudication_event(
    session: Session, *, claim_id: str, status: str, reviewer: str, reason: str,
    recorded_at: datetime, actual_outcome: bool | None = None,
    outcome_definition_version: str | None = None, evaluation_id: str | None = None,
    evidence_urls: list[str] | None = None,
) -> ForecastAdjudicationEventRow:
    if status not in ADJUDICATION_STATUSES:
        raise ValueError("unsupported adjudication status")
    claim = session.get(SourceClaimRow, claim_id)
    if claim is None:
        raise ValueError("forecast claim does not exist")
    if recorded_at.tzinfo is None or recorded_at.utcoffset() is None:
        raise ValueError("recorded_at must be timezone-aware")
    if not reviewer.strip() or not reason.strip():
        raise ValueError("reviewer and reason are required")
    urls = evidence_urls or []
    for url in urls:
        parsed = urlsplit(url)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise ValueError("adjudication evidence URLs must be absolute HTTP(S) URLs")
    latest = _latest_event(session, claim_id)
    previous_status = latest.status if latest else ("resolved" if session.scalar(
        select(SourceForecastEvaluationRow.id).where(SourceForecastEvaluationRow.claim_id == claim_id)
    ) else None)
    if status not in _ALLOWED_TRANSITIONS[previous_status]:
        raise ValueError(f"invalid adjudication transition from {previous_status} to {status}")
    if status in {"disputed", "overturned"} and (not reason.strip() or not urls):
        raise ValueError("disputed or overturned events require a reason and evidence URL")
    if status == "resolved" and (actual_outcome is None or not outcome_definition_version or not outcome_definition_version.strip()):
        raise ValueError("resolved adjudication requires an outcome and definition version")
    if status != "resolved" and actual_outcome is not None:
        raise ValueError("only resolved adjudication events may set an actual outcome")
    if evaluation_id and session.get(SourceForecastEvaluationRow, evaluation_id) is None:
        raise ValueError("linked forecast evaluation does not exist")
    event = ForecastAdjudicationEventRow(
        claim_id=claim_id, evaluation_id=evaluation_id, status=status, actual_outcome=actual_outcome,
        outcome_definition_version=outcome_definition_version.strip() if outcome_definition_version else None,
        reason=reason.strip(), evidence_urls=urls, reviewer=reviewer.strip(),
        supersedes_event_id=latest.id if latest else None, recorded_at=recorded_at.astimezone(UTC),
    )
    session.add(event)
    session.flush()
    return event


def build_source_scorecard(session: Session, *, category: str, horizon: str, source_key: str | None = None,
    author_name: str | None = None, minimum_sample: int = MINIMUM_SCORECARD_SAMPLE) -> ReliabilityScorecard:
    if not source_key and not author_name:
        raise ValueError("scorecard must be scoped to a source or analyst")
    query = select(SourceForecastEvaluationRow).where(
        SourceForecastEvaluationRow.category == category.strip().lower(),
        SourceForecastEvaluationRow.horizon_bucket == horizon,
    )
    if source_key:
        query = query.where(SourceForecastEvaluationRow.source_key == source_key.strip().lower())
    if author_name:
        query = query.where(SourceForecastEvaluationRow.author_name == author_name.strip())
    rows = list(session.scalars(query.order_by(SourceForecastEvaluationRow.resolved_at)).all())
    probabilities, outcomes, baselines = [], [], []
    excluded = {"pending": 0, "provisional": 0, "disputed": 0, "overturned": 0}
    for row in rows:
        event = _latest_event(session, row.claim_id)
        if event and event.status != "resolved":
            excluded[event.status] += 1
            continue
        probabilities.append(row.forecast_probability)
        outcomes.append(event.actual_outcome if event and event.actual_outcome is not None else row.actual_outcome)
        baselines.append(row.baseline_probability)
    score = score_reliability(probabilities, outcomes, baseline_probabilities=baselines, minimum_sample=minimum_sample)
    return ReliabilityScorecard(**{
        **score.__dict__,
        "excluded_pending": excluded["pending"], "excluded_provisional": excluded["provisional"],
        "excluded_disputed": excluded["disputed"], "excluded_overturned": excluded["overturned"],
    })
