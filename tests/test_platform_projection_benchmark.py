from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

from app.services.platform_projection_benchmark import (
    build_platform_projection_snapshot,
    platform_projection_comparison_report,
    parse_platform_projection_csv,
)

NOW = datetime(2026, 12, 1, 12, tzinfo=UTC)
HASH = "a" * 64


def snapshot(**overrides):
    values = {
        "platform_name": "Yahoo",
        "source_record_id": "yahoo-proj-1",
        "player_id": "player-1",
        "position": "RB",
        "projected_points": 15.0,
        "scoring_format": "ppr",
        "league_configuration_hash": HASH,
        "observed_at": datetime(2026, 12, 1, 10, tzinfo=UTC),
        "retrieved_at": datetime(2026, 12, 1, 11, tzinfo=UTC),
        "issued_at": NOW,
    }
    values.update(overrides)
    return build_platform_projection_snapshot(**values)


def pair(*, dna=18.0, platform=15.0, actual=20.0, scoring="ppr", player="player-1"):
    prediction = SimpleNamespace(
        evidence_snapshot={"platform_projection": snapshot(projected_points=platform, scoring_format=scoring)},
        subject_id=player,
        position="RB",
        scoring_format=scoring,
        predicted_value=dna,
    )
    outcome = SimpleNamespace(actual_value=actual)
    return prediction, outcome


def test_platform_snapshot_requires_timezone_aware_timestamps():
    with pytest.raises(ValueError, match="timezone"):
        snapshot(observed_at=datetime(2026, 12, 1, 10))


def test_platform_snapshot_rejects_data_after_dna_forecast_cutoff():
    with pytest.raises(ValueError, match="forecast cutoff"):
        snapshot(retrieved_at=datetime(2026, 12, 1, 13, tzinfo=UTC))


def test_platform_snapshot_rejects_retrieval_before_observation():
    with pytest.raises(ValueError, match="cannot precede"):
        snapshot(
            observed_at=datetime(2026, 12, 1, 11, 30, tzinfo=UTC),
            retrieved_at=datetime(2026, 12, 1, 11, tzinfo=UTC),
        )


def test_report_compares_dna_and_platform_on_same_actuals():
    report = platform_projection_comparison_report(
        [pair(dna=18.0, platform=15.0, actual=20.0),
         pair(dna=12.0, platform=16.0, actual=10.0)]
    )
    yahoo = report["platforms"]["Yahoo"]["ppr"]
    assert yahoo["paired_count"] == 2
    assert yahoo["dna"]["mae"] == 2.0
    assert yahoo["platform"]["mae"] == 5.5
    assert yahoo["mae_advantage_points"] == 3.5
    assert yahoo["dna_lower_absolute_error_count"] == 2
    assert yahoo["platform_lower_absolute_error_count"] == 0
    assert yahoo["by_position"]["RB"]["paired_count"] == 2


def test_report_excludes_missing_outcomes_and_identity_or_scoring_mismatch():
    mismatched_player = pair()
    mismatched_player[0].evidence_snapshot["platform_projection"]["player_id"] = "other"
    mismatched_scoring = pair()
    mismatched_scoring[0].evidence_snapshot["platform_projection"]["scoring_format"] = "half_ppr"
    unresolved = (pair()[0], None)
    report = platform_projection_comparison_report(
        [mismatched_player, mismatched_scoring, unresolved]
    )
    assert report["captured_platform_baselines"] == 3
    assert report["unresolved_platform_baselines"] == 1
    assert report["excluded_mismatched_or_invalid_baselines"] == 2
    assert report["status"] == "awaiting_paired_outcomes"


def test_report_does_not_claim_accuracy_when_no_platform_baseline_exists():
    prediction = SimpleNamespace(evidence_snapshot={}, subject_id="player-1")
    report = platform_projection_comparison_report([(prediction, None)])
    assert report["status"] == "awaiting_paired_outcomes"
    assert report["captured_platform_baselines"] == 0



def test_report_never_pools_different_scoring_formats():
    report = platform_projection_comparison_report([
        pair(dna=18.0, platform=15.0, actual=20.0, scoring="ppr"),
        pair(dna=18.0, platform=15.0, actual=20.0, scoring="half_ppr"),
    ])
    assert report["platforms"]["Yahoo"]["ppr"]["paired_count"] == 1
    assert report["platforms"]["Yahoo"]["half_ppr"]["paired_count"] == 1



CSV_HEADER = (
    "platform_name,source_record_id,player_id,position,projected_points,"
    "scoring_format,league_configuration_hash,observed_at,retrieved_at"
)


def test_csv_import_parses_only_same_league_and_scoring_pre_kickoff_snapshots():
    row = (
        f"Yahoo,yahoo-1,player-1,RB,17.4,ppr,{HASH},"
        "2026-12-01T10:00:00+00:00,2026-12-01T10:01:00+00:00"
    )
    snapshots = parse_platform_projection_csv(
        CSV_HEADER + "\\n" + row,
        expected_league_configuration_hash=HASH,
        expected_scoring_format="ppr",
        issued_at=NOW,
    )
    assert len(snapshots) == 1
    assert snapshots[0]["player_id"] == "player-1"
    assert snapshots[0]["projected_points"] == 17.4
    assert snapshots[0]["comparison_status"] == "paired_same_player_same_scoring"


def test_csv_import_rejects_wrong_scoring_or_league_configuration():
    row = (
        f"Yahoo,yahoo-1,player-1,RB,17.4,half_ppr,{HASH},"
        "2026-12-01T10:00:00+00:00,2026-12-01T10:01:00+00:00"
    )
    with pytest.raises(ValueError, match="scoring format"):
        parse_platform_projection_csv(
            CSV_HEADER + "\\n" + row,
            expected_league_configuration_hash=HASH,
            expected_scoring_format="ppr",
            issued_at=NOW,
        )


def test_csv_import_rejects_duplicate_players_and_post_cutoff_values():
    row = (
        f"Yahoo,yahoo-1,player-1,RB,17.4,ppr,{HASH},"
        "2026-12-01T10:00:00+00:00,2026-12-01T10:01:00+00:00"
    )
    with pytest.raises(ValueError, match="unique"):
        parse_platform_projection_csv(
            CSV_HEADER + "\\n" + row + "\\n" + row,
            expected_league_configuration_hash=HASH,
            expected_scoring_format="ppr",
            issued_at=NOW,
        )
    late_row = row.replace("10:01:00", "13:01:00")
    with pytest.raises(ValueError, match="forecast cutoff"):
        parse_platform_projection_csv(
            CSV_HEADER + "\\n" + late_row,
            expected_league_configuration_hash=HASH,
            expected_scoring_format="ppr",
            issued_at=NOW,
        )
