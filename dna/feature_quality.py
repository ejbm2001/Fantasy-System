"""Point-in-time evidence quality gate for D.N.A. model features.

A feature is model-eligible only when provenance, timestamps, entity identity,
league/scoring scope, season/week and freshness all pass. Conflicting values
for the same entity/feature are quarantined rather than silently averaged.
"""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from math import isfinite


def _utc(value: str | datetime) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00")) if isinstance(value, str) else value
    if parsed.tzinfo is None:
        raise ValueError("timestamps must be timezone-aware")
    return parsed.astimezone(UTC)


@dataclass(frozen=True)
class FeatureEvidence:
    entity_id: str
    entity_type: str
    feature_name: str
    value: float
    observed_at: str
    ingested_at: str
    source: str
    source_record_id: str
    season: int
    week: int
    league_id: str
    scoring_format: str

    def __post_init__(self) -> None:
        required = (
            self.entity_id, self.entity_type, self.feature_name, self.source,
            self.source_record_id, self.league_id, self.scoring_format,
        )
        if any(not item.strip() for item in required):
            raise ValueError("entity, feature, provenance and league scope fields are required")
        if not isfinite(float(self.value)):
            raise ValueError("feature value must be finite")
        if self.season < 2000 or not 1 <= self.week <= 22:
            raise ValueError("season or week is outside supported bounds")
        observed, ingested = _utc(self.observed_at), _utc(self.ingested_at)
        if ingested < observed:
            raise ValueError("ingestion timestamp cannot precede observation timestamp")


@dataclass(frozen=True)
class FeatureRejection:
    record: FeatureEvidence
    reason: str


@dataclass(frozen=True)
class FeatureGateReport:
    accepted: tuple[FeatureEvidence, ...]
    rejected: tuple[FeatureRejection, ...]
    missing_required_features: tuple[str, ...] = ()

    @property
    def accepted_count(self) -> int:
        return len(self.accepted)

    @property
    def rejected_count(self) -> int:
        return len(self.rejected)

    @property
    def eligible(self) -> bool:
        return bool(self.accepted) and not self.rejected and not self.missing_required_features


def validate_feature_evidence(
    records: Sequence[FeatureEvidence],
    *,
    cutoff: str | datetime,
    league_id: str,
    scoring_format: str,
    season: int,
    target_week: int,
    max_age_seconds: Mapping[str, int] | None = None,
    trusted_sources: Sequence[str] | None = None,
    required_features: Sequence[str] = (),
) -> FeatureGateReport:
    """Validate evidence against one decision context and quarantine conflicts.

    Freshness is measured from source observation time, not ingestion time.
    Conflicting values for one entity/feature reject the whole group. Identical
    duplicate values are deduplicated. Required feature names are checked after
    validation so absent evidence remains explicitly unknown.
    """
    decision_time = _utc(cutoff)
    age_limits = dict(max_age_seconds or {})
    if any(seconds < 0 for seconds in age_limits.values()):
        raise ValueError("freshness limits must be non-negative")
    trusted = set(trusted_sources) if trusted_sources is not None else None
    accepted_candidates: list[FeatureEvidence] = []
    rejected: list[FeatureRejection] = []

    for row in records:
        observed, ingested = _utc(row.observed_at), _utc(row.ingested_at)
        reason = None
        if observed > decision_time:
            reason = "observed_after_cutoff"
        elif ingested > decision_time:
            reason = "ingested_after_cutoff"
        elif row.league_id != league_id:
            reason = "league_scope_mismatch"
        elif row.scoring_format != scoring_format:
            reason = "scoring_scope_mismatch"
        elif row.season != season:
            reason = "season_scope_mismatch"
        elif row.week > target_week:
            reason = "future_week_feature"
        elif trusted is not None and row.source not in trusted:
            reason = "untrusted_source"
        elif row.feature_name in age_limits and (
            decision_time - observed
        ).total_seconds() > age_limits[row.feature_name]:
            reason = "stale_feature"
        if reason:
            rejected.append(FeatureRejection(row, reason))
        else:
            accepted_candidates.append(row)

    groups: dict[tuple[str, str], list[FeatureEvidence]] = defaultdict(list)
    for row in accepted_candidates:
        groups[(row.entity_id, row.feature_name)].append(row)

    accepted: list[FeatureEvidence] = []
    for group in groups.values():
        distinct_values = {float(row.value) for row in group}
        if len(distinct_values) > 1:
            rejected.extend(FeatureRejection(row, "conflicting_source_values") for row in group)
            continue
        winner = max(
            group,
            key=lambda row: (_utc(row.observed_at), _utc(row.ingested_at), row.source),
        )
        accepted.append(winner)

    accepted.sort(key=lambda row: (row.entity_type, row.entity_id, row.feature_name))
    rejected.sort(key=lambda item: (
        item.record.entity_type, item.record.entity_id, item.record.feature_name, item.reason
    ))
    present = {row.feature_name for row in accepted}
    missing = tuple(sorted(set(required_features) - present))
    return FeatureGateReport(tuple(accepted), tuple(rejected), missing)
