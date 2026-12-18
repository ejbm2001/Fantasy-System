from datetime import UTC, datetime, timedelta

import pytest

from app.services.point_in_time_evidence import (
    PointInTimeEvidence,
    build_point_in_time_snapshot,
)

ISSUED = datetime(2026, 12, 18, 18, 0, tzinfo=UTC)


def evidence(evidence_id="e1", **overrides):
    values = {
        "evidence_id": evidence_id,
        "category": "player_usage",
        "status": "verified",
        "source": "official_team_report",
        "source_record_id": "report-123",
        "observed_at": ISSUED - timedelta(hours=2),
        "available_at": ISSUED - timedelta(hours=1),
        "retrieved_at": ISSUED - timedelta(minutes=30),
        "value": {"snap_share": 0.82},
        "confidence": 0.95,
    }
    values.update(overrides)
    return PointInTimeEvidence.model_validate(values)


def test_includes_only_evidence_available_by_issue_time():
    future = evidence(
        "future",
        available_at=ISSUED + timedelta(minutes=1),
        retrieved_at=ISSUED + timedelta(minutes=2),
    )
    result = build_point_in_time_snapshot(
        [evidence(), future], issued_at=ISSUED, required_categories=("player_usage",)
    )
    assert result["point_in_time_safe"] is False
    assert result["readiness"] == "incomplete_or_unsafe"
    assert [item["evidence_id"] for item in result["included_evidence"]] == ["e1"]
    assert result["excluded_evidence"] == [{
        "evidence_id": "future",
        "reason": "not_yet_public_at_forecast_issue",
    }]


def test_retrieval_after_issue_is_a_temporal_violation():
    late = evidence("late", retrieved_at=ISSUED + timedelta(seconds=1))
    result = build_point_in_time_snapshot([late], issued_at=ISSUED)
    assert result["point_in_time_safe"] is False
    assert result["excluded_evidence"][0]["reason"] == "retrieved_after_forecast_issue"


def test_expired_evidence_is_excluded_without_claiming_future_leakage():
    expired = evidence("expired", valid_until=ISSUED - timedelta(seconds=1))
    result = build_point_in_time_snapshot([expired], issued_at=ISSUED)
    assert result["point_in_time_safe"] is True
    assert result["excluded_evidence"][0]["reason"] == "evidence_expired_before_forecast_issue"


def test_unknown_evidence_is_not_counted_toward_required_categories():
    unknown = evidence("unknown", status="unknown", source=None, source_record_id=None)
    result = build_point_in_time_snapshot(
        [unknown], issued_at=ISSUED, required_categories=("player_usage",)
    )
    assert result["included_count"] == 0
    assert result["missing_categories"] == ["player_usage"]
    assert result["readiness"] == "incomplete_or_unsafe"


def test_required_categories_gate_readiness():
    result = build_point_in_time_snapshot(
        [evidence()], issued_at=ISSUED, required_categories=("player_usage", "weather")
    )
    assert result["missing_categories"] == ["weather"]
    assert result["readiness"] == "incomplete_or_unsafe"


def test_snapshot_hash_is_deterministic_and_order_independent():
    first = build_point_in_time_snapshot([evidence("b"), evidence("a")], issued_at=ISSUED)
    second = build_point_in_time_snapshot([evidence("a"), evidence("b")], issued_at=ISSUED)
    assert first["snapshot_id"] == second["snapshot_id"]


def test_duplicate_evidence_ids_are_rejected():
    with pytest.raises(ValueError, match="unique"):
        build_point_in_time_snapshot([evidence("same"), evidence("same")], issued_at=ISSUED)


def test_verified_evidence_requires_source_identity():
    with pytest.raises(ValueError, match="source and source_record_id"):
        evidence(source=None)


def test_naive_timestamps_are_rejected():
    with pytest.raises(ValueError, match="timezone"):
        evidence(available_at=datetime(2026, 12, 18, 17, 0))


def test_evidence_cannot_be_retrieved_before_public_availability():
    with pytest.raises(ValueError, match="retrieved before"):
        evidence(retrieved_at=ISSUED - timedelta(hours=2))


def test_snapshot_records_source_and_timing_provenance():
    result = build_point_in_time_snapshot([evidence()], issued_at=ISSUED)
    row = result["included_evidence"][0]
    assert row["source"] == "official_team_report"
    assert row["source_record_id"] == "report-123"
    assert row["available_at"] < row["retrieved_at"]
