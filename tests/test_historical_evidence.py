from datetime import UTC, datetime

from scripts.build_historical_evidence import (
    depth_chart_as_of,
    depth_chart_week_proxy,
    injuries_as_of,
    transactions_before_cutoff,
)


def test_injury_evidence_excludes_records_after_forecast_cutoff():
    cutoff = datetime(2024, 9, 8, 12, tzinfo=UTC)
    rows = [
        {"season": 2024, "week": 1, "gsis_id": "a", "date_modified": "2024-09-07T12:00:00Z"},
        {"season": 2024, "week": 1, "gsis_id": "b", "date_modified": "2024-09-08T13:00:00Z"},
        {"season": 2024, "week": 1, "gsis_id": "c", "date_modified": None},
        {"season": 2024, "week": 2, "gsis_id": "d", "date_modified": "2024-09-07T10:00:00Z"},
    ]
    assert [row["gsis_id"] for row in injuries_as_of(rows, 2024, 1, cutoff)] == ["a"]


def test_depth_chart_uses_latest_team_snapshot_no_later_than_cutoff():
    cutoff = datetime(2024, 9, 8, 12, tzinfo=UTC)
    rows = [
        {"team": "BUF", "gsis_id": "old", "dt": "2024-09-06T10:00:00Z"},
        {"team": "BUF", "gsis_id": "new", "dt": "2024-09-07T10:00:00Z"},
        {"team": "BUF", "gsis_id": "future", "dt": "2024-09-08T13:00:00Z"},
        {"team": "KC", "gsis_id": "kc", "dt": "2024-09-07T09:00:00Z"},
    ]
    assert {row["gsis_id"] for row in depth_chart_as_of(rows, cutoff)} == {"new", "kc"}


def test_date_only_transactions_exclude_same_day_and_future_events():
    cutoff = datetime(2024, 9, 8, 12, tzinfo=UTC)
    rows = [
        {"date": "2024-09-07", "gsis_id": "prior"},
        {"date": "2024-09-08", "gsis_id": "same_day"},
        {"date": "2024-09-09", "gsis_id": "future"},
    ]
    assert [row["gsis_id"] for row in transactions_before_cutoff(rows, cutoff)] == ["prior"]


def test_legacy_week_depth_chart_rows_are_proxy_not_timestamped_evidence():
    rows = [
        {"season": 2024, "week": 2, "game_type": "REG", "gsis_id": "current"},
        {"season": 2024, "week": 1, "game_type": "REG", "gsis_id": "prior"},
        {"season": 2024, "week": 2, "game_type": "POST", "gsis_id": "post"},
    ]
    assert [row["gsis_id"] for row in depth_chart_week_proxy(rows, 2024, 2)] == ["current"]
    assert depth_chart_as_of(rows, datetime(2024, 9, 8, 12, tzinfo=UTC)) == []
