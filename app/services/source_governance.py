"""Fail-closed, database-backed source governance for forecast evidence."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import SourceGovernanceRow, SourceRegistryRow


@dataclass(frozen=True)
class SourceEligibility:
    eligible: bool
    reason: str


def _utc(value: datetime | None, field: str) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None or value.utcoffset() is None:
        # SQLite strips timezone metadata. Persisted values are normalized to UTC
        # on write; restore that known convention when reading them back.
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def evaluate_source_eligibility(
    session: Session,
    *,
    provider_key: str,
    category: str,
    entity_type: str,
    observed_at: datetime | None,
    retrieved_at: datetime,
    now: datetime,
) -> SourceEligibility:
    """Check exact source approval, license, timestamp semantics, coverage and age.

    Missing policy or observation timestamps are never inferred from retrieval
    time. This intentionally blocks legacy evidence until its source is reviewed
    and point-in-time observation metadata is available.
    """
    provider = provider_key.strip().lower()
    category = category.strip().lower()
    entity = entity_type.strip().lower()
    if not provider or not category or not entity:
        return SourceEligibility(False, "source_scope_missing")
    checked = _utc(now, "now")
    retrieved = _utc(retrieved_at, "retrieved_at")
    observed = _utc(observed_at, "observed_at")
    if checked is None or retrieved is None:
        return SourceEligibility(False, "source_timestamps_missing")
    if observed is None:
        return SourceEligibility(False, "source_observation_timestamp_missing")
    if observed > retrieved:
        return SourceEligibility(False, "source_observed_after_retrieval")
    if retrieved > checked or observed > checked:
        return SourceEligibility(False, "source_evidence_future_dated")

    source = session.scalar(select(SourceRegistryRow).where(SourceRegistryRow.provider_key == provider))
    if source is None or not source.enabled:
        return SourceEligibility(False, "source_not_enabled")
    if category not in (source.supported_categories or []):
        return SourceEligibility(False, "source_category_not_approved")

    policy = session.get(SourceGovernanceRow, provider)
    if policy is None or not policy.active:
        return SourceEligibility(False, "source_governance_not_active")
    if policy.trust_tier not in {"primary_authorized", "secondary_corroboration"}:
        return SourceEligibility(False, "source_trust_tier_not_authorized")
    if policy.license_status != "confirmed":
        return SourceEligibility(False, "source_license_not_confirmed")
    if policy.timestamp_semantics not in {"source_observed_at", "published_at"}:
        return SourceEligibility(False, "source_timestamp_semantics_not_point_in_time")
    if entity not in (policy.supported_entity_types or []):
        return SourceEligibility(False, "source_entity_type_not_covered")
    age_limit = (policy.freshness_seconds or {}).get(category)
    if isinstance(age_limit, bool) or not isinstance(age_limit, int) or age_limit <= 0:
        return SourceEligibility(False, "source_freshness_policy_missing")
    reviewed = _utc(policy.reviewed_at, "reviewed_at")
    if reviewed is None or reviewed > checked:
        return SourceEligibility(False, "source_policy_review_future_dated")
    if not policy.policy_version.strip() or not policy.reviewed_by.strip() or not policy.review_reference.strip():
        return SourceEligibility(False, "source_policy_review_provenance_missing")
    if (checked - observed).total_seconds() > age_limit:
        return SourceEligibility(False, "source_observation_stale")
    return SourceEligibility(True, "eligible")
