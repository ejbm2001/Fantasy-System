from datetime import UTC, datetime, timedelta

from dna.feature_quality import FeatureEvidence
from dna.feature_pipeline import run_gated_inference
from dna.source_registry import LicenseStatus, SourceProfile, SourceRegistry, TimestampSemantics, TrustTier

CUTOFF = datetime(2026, 12, 30, 16, tzinfo=UTC)

def make_record(*, source="approved", feature="targets", league="league-x"):
    observed = CUTOFF - timedelta(minutes=1)
    return FeatureEvidence(
        entity_id="p-1", entity_type="player", feature_name=feature, value=8.0,
        observed_at=observed.isoformat(), ingested_at=(observed + timedelta(seconds=1)).isoformat(),
        source=source, source_record_id="r-1", season=2026, week=17,
        league_id=league, scoring_format="half-ppr",
    )

def make_registry():
    return SourceRegistry((SourceProfile(
        source_id="approved", display_name="Approved fixture",
        trust_tier=TrustTier.PRIMARY_AUTHORIZED, license_status=LicenseStatus.CONFIRMED,
        timestamp_semantics=TimestampSemantics.PUBLISHED_AT,
        supported_features=("targets",), supported_entity_types=("player",),
        max_age_seconds=(("targets", 600),),
    ),))

def invoke(records, *, transform, predict):
    return run_gated_inference(
        records, registry=make_registry(), cutoff=CUTOFF.isoformat(),
        league_id="league-x", scoring_format="half-ppr", season=2026,
        target_week=17, required_features=("targets",), model_version="test-model-v1",
        transform=transform, predict=predict,
    )

def test_inference_is_blocked_before_transform_for_unregistered_source():
    calls = []
    result = invoke([make_record(source="unknown")],
                    transform=lambda rows: calls.append("transform"),
                    predict=lambda features: calls.append("predict"))
    assert result.status == "blocked_by_evidence_policy"
    assert result.prediction is None
    assert calls == []

def test_inference_is_blocked_before_transform_for_scope_mismatch():
    calls = []
    result = invoke([make_record(league="another-league")],
                    transform=lambda rows: calls.append("transform"),
                    predict=lambda features: calls.append("predict"))
    assert result.status == "blocked_by_evidence_policy"
    assert calls == []

def test_only_accepted_evidence_reaches_transform_and_prediction():
    transformed = []
    result = invoke([make_record()],
                    transform=lambda rows: transformed.extend(rows) or {"targets": rows[0].value},
                    predict=lambda features: features["targets"] * 2)
    assert result.status == "completed"
    assert result.prediction == 16.0
    assert len(transformed) == 1
    assert result.model_version == "test-model-v1"

def test_missing_required_feature_blocks_prediction():
    calls = []
    result = invoke([make_record(feature="routes")],
                    transform=lambda rows: calls.append("transform"),
                    predict=lambda features: calls.append("predict"))
    assert result.status == "blocked_by_evidence_policy"
    assert result.policy_report.gate.missing_required_features == ("targets",)
    assert calls == []
