import pytest

from dna.feature_quality import FeatureEvidence, validate_feature_evidence

CUTOFF = "2026-10-01T12:00:00Z"


def evidence(**overrides):
    values = dict(
        entity_id="player:123", entity_type="player", feature_name="route_participation",
        value=0.82, observed_at="2026-10-01T10:00:00Z",
        ingested_at="2026-10-01T10:01:00Z", source="trusted-feed",
        source_record_id="record-1", season=2026, week=5,
        league_id="league-1", scoring_format="PPR",
    )
    values.update(overrides)
    return FeatureEvidence(**values)


def gate(rows, **overrides):
    args = dict(
        cutoff=CUTOFF, league_id="league-1", scoring_format="PPR",
        season=2026, target_week=5,
    )
    args.update(overrides)
    return validate_feature_evidence(rows, **args)


def test_accepts_fully_scoped_fresh_point_in_time_feature():
    report = gate([evidence()])
    assert report.accepted_count == 1
    assert report.rejected_count == 0
    assert report.eligible


@pytest.mark.parametrize(("changes", "reason"), [
    ({"observed_at": "2026-10-01T12:01:00Z", "ingested_at": "2026-10-01T12:02:00Z"}, "observed_after_cutoff"),
    ({"ingested_at": "2026-10-01T12:01:00Z"}, "ingested_after_cutoff"),
    ({"league_id": "other-league"}, "league_scope_mismatch"),
    ({"scoring_format": "Half-PPR"}, "scoring_scope_mismatch"),
    ({"season": 2025}, "season_scope_mismatch"),
    ({"week": 6}, "future_week_feature"),
])
def test_rejects_late_or_wrong_scope_evidence(changes, reason):
    report = gate([evidence(**changes)])
    assert report.accepted_count == 0
    assert [item.reason for item in report.rejected] == [reason]


def test_rejects_stale_feature_using_observation_time():
    report = gate(
        [evidence(observed_at="2026-09-30T00:00:00Z",
                  ingested_at="2026-09-30T00:01:00Z")],
        max_age_seconds={"route_participation": 3600},
    )
    assert report.rejected[0].reason == "stale_feature"


def test_rejects_untrusted_source_when_allowlist_is_configured():
    report = gate([evidence()], trusted_sources=["official-feed"])
    assert report.rejected[0].reason == "untrusted_source"


def test_quarantines_all_conflicting_source_values_instead_of_averaging():
    first = evidence(source="feed-a", source_record_id="a", value=0.82)
    second = evidence(source="feed-b", source_record_id="b", value=0.41)
    report = gate([first, second])
    assert report.accepted_count == 0
    assert report.rejected_count == 2
    assert {item.reason for item in report.rejected} == {"conflicting_source_values"}


def test_deduplicates_identical_values_and_keeps_latest_observation():
    older = evidence(source_record_id="older")
    newer = evidence(
        source_record_id="newer", observed_at="2026-10-01T11:00:00Z",
        ingested_at="2026-10-01T11:01:00Z",
    )
    report = gate([older, newer])
    assert report.accepted_count == 1
    assert report.accepted[0].source_record_id == "newer"


def test_rejects_naive_timestamps_and_ingestion_before_observation():
    with pytest.raises(ValueError, match="timezone-aware"):
        evidence(observed_at="2026-10-01T10:00:00")
    with pytest.raises(ValueError, match="cannot precede"):
        evidence(ingested_at="2026-10-01T09:00:00Z")


def test_non_finite_feature_values_are_rejected_at_construction():
    with pytest.raises(ValueError, match="finite"):
        evidence(value=float("nan"))


def test_report_marks_mixed_batch_ineligible_if_any_evidence_is_rejected():
    report = gate([evidence(), evidence(league_id="wrong")])
    assert report.accepted_count == 1
    assert report.rejected_count == 1
    assert not report.eligible


def test_empty_batch_is_not_eligible():
    assert not gate([]).eligible


def test_missing_required_feature_is_explicit_and_blocks_eligibility():
    report = gate([evidence()], required_features=["route_participation", "snap_share"])
    assert report.missing_required_features == ("snap_share",)
    assert not report.eligible


def test_negative_freshness_limit_is_rejected():
    with pytest.raises(ValueError, match="non-negative"):
        gate([evidence()], max_age_seconds={"route_participation": -1})
