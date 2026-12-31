"""Explicit, auditable source policy for point-in-time D.N.A. evidence."""
from __future__ import annotations
from dataclasses import dataclass
from collections.abc import Sequence
from datetime import UTC, datetime
from enum import StrEnum
from .feature_quality import FeatureEvidence, FeatureGateReport, FeatureRejection, validate_feature_evidence

class TrustTier(StrEnum):
    PRIMARY_AUTHORIZED = "primary_authorized"
    SECONDARY_CORROBORATION = "secondary_corroboration"
    COMMUNITY_UNVERIFIED = "community_unverified"
    UNKNOWN = "unknown"

class LicenseStatus(StrEnum):
    CONFIRMED = "confirmed"
    UNKNOWN = "unknown"
    RESTRICTED = "restricted"

class TimestampSemantics(StrEnum):
    SOURCE_OBSERVED_AT = "source_observed_at"
    PUBLISHED_AT = "published_at"
    RETRIEVED_ONLY = "retrieved_only"
    UNKNOWN = "unknown"

@dataclass(frozen=True)
class SourceProfile:
    source_id: str
    display_name: str
    trust_tier: TrustTier
    license_status: LicenseStatus
    timestamp_semantics: TimestampSemantics
    supported_features: tuple[str, ...]
    supported_entity_types: tuple[str, ...]
    max_age_seconds: tuple[tuple[str, int], ...]
    known_lag_seconds: int | None = None
    coverage_notes: str = ""
    correction_policy: str = "unknown"
    source_documentation: str = ""

    def __post_init__(self) -> None:
        required = (self.source_id, self.display_name, *self.supported_features, *self.supported_entity_types)
        if any(not isinstance(value, str) or not value.strip() for value in required):
            raise ValueError("source identity, display name and coverage entries are required")
        if len(set(self.supported_features)) != len(self.supported_features):
            raise ValueError("supported_features must be unique")
        if len(set(self.supported_entity_types)) != len(self.supported_entity_types):
            raise ValueError("supported_entity_types must be unique")
        if self.known_lag_seconds is not None and (
            isinstance(self.known_lag_seconds, bool) or self.known_lag_seconds < 0
        ):
            raise ValueError("known_lag_seconds cannot be negative")
        names = [name for name, _ in self.max_age_seconds]
        if len(set(names)) != len(names) or any(
            not name.strip() or isinstance(age, bool) or not isinstance(age, int) or age < 0
            for name, age in self.max_age_seconds
        ):
            raise ValueError("freshness policies must have unique features and non-negative integer ages")

@dataclass(frozen=True)
class SourcePolicyRejection:
    record: FeatureEvidence
    reason: str

@dataclass(frozen=True)
class SourcePolicyReport:
    gate: FeatureGateReport
    policy_rejections: tuple[SourcePolicyRejection, ...]

    @property
    def eligible(self) -> bool:
        return self.gate.eligible and not self.policy_rejections

class SourceRegistry:
    """Exact-ID registry; unknown sources and unknown policy fail closed."""
    def __init__(self, profiles: Sequence[SourceProfile] = ()) -> None:
        indexed: dict[str, SourceProfile] = {}
        for profile in profiles:
            if profile.source_id in indexed:
                raise ValueError(f"duplicate source_id: {profile.source_id}")
            indexed[profile.source_id] = profile
        self._profiles = dict(indexed)

    @property
    def profiles(self) -> tuple[SourceProfile, ...]:
        return tuple(self._profiles[key] for key in sorted(self._profiles))

    def get(self, source_id: str) -> SourceProfile | None:
        return self._profiles.get(source_id)

    @staticmethod
    def _decision_time(value: str | datetime) -> datetime:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00")) if isinstance(value, str) else value
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            raise ValueError("cutoff must be timezone-aware")
        return parsed.astimezone(UTC)

    def validate(self, records: Sequence[FeatureEvidence], *, cutoff: str | datetime,
                 league_id: str, scoring_format: str, season: int, target_week: int,
                 required_features: Sequence[str] = ()) -> SourcePolicyReport:
        """Apply source authorization, coverage and source-specific freshness."""
        decision_time = self._decision_time(cutoff)
        eligible: list[FeatureEvidence] = []
        policy_rejections: list[SourcePolicyRejection] = []
        allowed_sources: set[str] = set()
        for row in records:
            profile = self._profiles.get(row.source)
            reason: str | None = None
            if profile is None:
                reason = "source_not_registered"
            elif profile.trust_tier not in {TrustTier.PRIMARY_AUTHORIZED, TrustTier.SECONDARY_CORROBORATION}:
                reason = "source_not_authorized_by_policy"
            elif profile.license_status != LicenseStatus.CONFIRMED:
                reason = "source_license_not_confirmed"
            elif profile.timestamp_semantics not in {TimestampSemantics.SOURCE_OBSERVED_AT, TimestampSemantics.PUBLISHED_AT}:
                reason = "source_timestamp_not_point_in_time"
            elif row.feature_name not in profile.supported_features:
                reason = "feature_not_in_source_coverage"
            elif row.entity_type not in profile.supported_entity_types:
                reason = "entity_type_not_in_source_coverage"
            else:
                limit = dict(profile.max_age_seconds).get(row.feature_name)
                if limit is not None:
                    observed = self._decision_time(row.observed_at)
                    if (decision_time - observed).total_seconds() > limit:
                        reason = "source_specific_stale_feature"
            if reason:
                policy_rejections.append(SourcePolicyRejection(row, reason))
            else:
                eligible.append(row)
                allowed_sources.add(row.source)
        core = validate_feature_evidence(
            eligible, cutoff=cutoff, league_id=league_id, scoring_format=scoring_format,
            season=season, target_week=target_week, trusted_sources=tuple(sorted(allowed_sources)),
            required_features=required_features,
        )
        combined = FeatureGateReport(
            accepted=core.accepted,
            rejected=core.rejected + tuple(FeatureRejection(item.record, item.reason) for item in policy_rejections),
            missing_required_features=core.missing_required_features,
        )
        return SourcePolicyReport(combined, tuple(policy_rejections))
