from __future__ import annotations

import copy

import pytest

from dna.evidence_features import materialize_point_in_time_features


HASH = "b" * 64
CUTOFF = "2026-09-10T12:00:00Z"


def row(**changes):
    result = {
        "player_id": "p1",
        "feature": "injury_status",
        "value": "questionable",
        "source": "authorized_injury_feed",
        "source_sha256": HASH,
        "observed_at": "2026-09-10T10:00:00Z",
        "retrieved_at": "2026-09-10T10:05:00Z",
        "timestamp_semantics": "source_observed",
        "trust_tier": "primary_authorized",
        "license_status": "confirmed",
    }
    result.update(changes)
    return result


def test_materializer_keeps_only_governed_timestamped_evidence_available_by_cutoff():
    result = materialize_point_in_time_features([
        row(),
        row(player_id="p2", observed_at="2026-09-10T12:01:00Z", retrieved_at="2026-09-10T12:02:00Z"),
        row(player_id="p3", retrieved_at="2026-09-10T12:01:00Z"),
        row(player_id="p4", license_status="unconfirmed"),
        row(player_id="p5", trust_tier="unreviewed"),
        row(player_id="p6", timestamp_semantics="proxy"),
    ], cutoff=CUTOFF)
    assert result["eligible_count"] == 1
    assert result["verified_count"] == 1
    assert result["model_consumption_allowed"] is True
    assert result["excluded_counts"] == {
        "license_not_confirmed": 1,
        "observed_after_cutoff": 1,
        "proxy_or_unknown_timestamp": 1,
        "retrieved_after_cutoff": 1,
        "source_not_governed": 1,
    }


def test_proxy_evidence_is_separate_and_never_marked_verified():
    result = materialize_point_in_time_features(
        [row(timestamp_semantics="proxy")], cutoff=CUTOFF, include_proxy=True
    )
    assert result["proxy_count"] == 1
    assert result["verified_count"] == 0
    assert result["features"][0]["evidence_status"] == "proxy"
    assert result["model_consumption_allowed"] is False


def test_conflicting_sources_are_preserved_not_silently_overwritten():
    result = materialize_point_in_time_features([
        row(value="questionable", source="feed-a"),
        row(value="active", source="feed-b"),
    ], cutoff=CUTOFF)
    assert {item["value"] for item in result["features"]} == {"questionable", "active"}
    assert len(result["features"]) == 2


@pytest.mark.parametrize("mutation, message", [
    (lambda r: r.update(observed_at="2026-09-10T10:00:00"), "timezone"),
    (lambda r: r.update(observed_at="2026-09-10T10:10:00Z"), "later than retrieved_at"),
    (lambda r: r.update(source_sha256="not-a-hash"), "SHA-256"),
    (lambda r: r.update(value=float("nan")), "finite"),
    (lambda r: r.update(value={"nested": "value"}), "scalar"),
    (lambda r: r.pop("observed_at"), "missing fields"),
])
def test_malformed_evidence_fails_closed(mutation, message):
    evidence = row()
    mutation(evidence)
    with pytest.raises(ValueError, match=message):
        materialize_point_in_time_features([evidence], cutoff=CUTOFF)


def test_input_is_not_mutated():
    evidence = [row()]
    original = copy.deepcopy(evidence)
    materialize_point_in_time_features(evidence, cutoff=CUTOFF)
    assert evidence == original


def test_empty_or_fully_excluded_evidence_cannot_feed_a_model():
    result = materialize_point_in_time_features(
        [row(retrieved_at="2026-09-10T12:01:00Z")], cutoff=CUTOFF
    )
    assert result["eligible_count"] == 0
    assert result["model_consumption_allowed"] is False
