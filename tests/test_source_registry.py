from datetime import UTC, datetime, timedelta
import pytest
from dna.feature_quality import FeatureEvidence
from dna.source_registry import LicenseStatus, SourceProfile, SourceRegistry, TimestampSemantics, TrustTier

CUTOFF = datetime(2026, 12, 30, 16, tzinfo=UTC)

def evidence(*, source="trusted-feed", feature="snap_share", observed=None, entity_type="player", league="league-a"):
    observed = observed or CUTOFF - timedelta(minutes=5)
    return FeatureEvidence(
        entity_id="player-1", entity_type=entity_type, feature_name=feature, value=72.5,
        observed_at=observed.isoformat(), ingested_at=(observed + timedelta(seconds=5)).isoformat(),
        source=source, source_record_id="record-1", season=2026, week=17,
        league_id=league, scoring_format="ppr",
    )

def profile(**overrides):
    values = dict(
        source_id="trusted-feed", display_name="Authorized test feed",
        trust_tier=TrustTier.PRIMARY_AUTHORIZED, license_status=LicenseStatus.CONFIRMED,
        timestamp_semantics=TimestampSemantics.SOURCE_OBSERVED_AT,
        supported_features=("snap_share", "targets"), supported_entity_types=("player",),
        max_age_seconds=(("snap_share", 3600), ("targets", 1800)),
        known_lag_seconds=60, coverage_notes="Test fixture only",
        correction_policy="Provider corrections supersede by source event ID",
        source_documentation="https://example.invalid/data-dictionary",
    )
    values.update(overrides)
    return SourceProfile(**values)

def validate(rows, registry=None, required=("snap_share",)):
    registry = registry or SourceRegistry((profile(),))
    return registry.validate(rows, cutoff=CUTOFF, league_id="league-a", scoring_format="ppr",
                             season=2026, target_week=17, required_features=required)

def test_registered_authorized_point_in_time_source_is_accepted():
    report = validate([evidence()])
    assert report.eligible and report.gate.accepted_count == 1
    assert not report.policy_rejections

@pytest.mark.parametrize(("changes", "reason"), [
    ({"source_id": "unlisted"}, "source_not_registered"),
    ({"trust_tier": TrustTier.COMMUNITY_UNVERIFIED}, "source_not_authorized_by_policy"),
    ({"license_status": LicenseStatus.UNKNOWN}, "source_license_not_confirmed"),
    ({"timestamp_semantics": TimestampSemantics.RETRIEVED_ONLY}, "source_timestamp_not_point_in_time"),
    ({"supported_features": ("targets",)}, "feature_not_in_source_coverage"),
    ({"supported_entity_types": ("team",)}, "entity_type_not_in_source_coverage"),
])
def test_untrusted_or_unsupported_sources_fail_closed(changes, reason):
    report = validate([evidence()], SourceRegistry((profile(**changes),)))
    assert not report.eligible
    assert report.policy_rejections[0].reason == reason

def test_source_specific_freshness_is_enforced():
    report = validate([evidence(observed=CUTOFF - timedelta(hours=2))])
    assert not report.eligible
    assert report.policy_rejections[0].reason == "source_specific_stale_feature"

def test_missing_required_feature_remains_explicitly_unknown():
    report = validate([evidence(feature="targets")])
    assert not report.eligible
    assert report.gate.missing_required_features == ("snap_share",)

def test_duplicate_source_ids_are_rejected():
    with pytest.raises(ValueError, match="duplicate source_id"):
        SourceRegistry((profile(), profile()))

def test_invalid_freshness_and_lag_values_are_rejected():
    with pytest.raises(ValueError):
        profile(max_age_seconds=(("snap_share", -1),))
    with pytest.raises(ValueError):
        profile(known_lag_seconds=-1)

def test_policy_and_core_gate_rejections_are_both_preserved():
    report = validate([evidence(league="league-b"), evidence(source="mystery")])
    reasons = {item.reason for item in report.gate.rejected}
    assert "league_scope_mismatch" in reasons
    assert "source_not_registered" in reasons
