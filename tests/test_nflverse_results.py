from datetime import UTC, datetime

import httpx
import pytest

from app.integrations.nflverse_results import (
    ResultsFeedError,
    fetch_weekly_player_results,
)


class StubClient:
    def __init__(self, response):
        self.response = response
        self.requested_url = None

    def get(self, url, *, timeout):
        self.requested_url = url
        return httpx.Response(
            self.response.status_code,
            headers=self.response.headers,
            text=self.response.text,
            request=httpx.Request("GET", url),
        )


def test_fetch_weekly_player_results_filters_week_and_records_provenance():
    csv = (
        "player_id,season,week,season_type,fantasy_points_ppr\n"
        "gsis-1,2026,14,REG,18.25\n"
        "gsis-2,2026,13,REG,9.0\n"
        "gsis-3,2026,14,POST,35.0\n"
    )
    client = StubClient(httpx.Response(200, text=csv))
    retrieved = datetime(2026, 12, 10, 12, tzinfo=UTC)
    rows = fetch_weekly_player_results(2026, 14, retrieved_at=retrieved, client=client)
    assert len(rows) == 1
    assert rows[0].player_id == "gsis-1"
    assert rows[0].fantasy_points_ppr == 18.25
    assert rows[0].source == "nflverse:stats_player_week"
    assert rows[0].retrieved_at == retrieved
    assert rows[0].season_type == "REG"
    postseason = fetch_weekly_player_results(2026, 14, season_type="POST", client=client)
    assert len(postseason) == 1
    assert postseason[0].player_id == "gsis-3"
    assert postseason[0].season_type == "POST"
    assert client.requested_url.endswith("stats_player_week_2026.csv")


def test_fetch_rejects_schema_drift():
    client = StubClient(httpx.Response(200, text="player_id,week\ngsis-1,14\n"))
    with pytest.raises(ResultsFeedError, match="missing required columns"):
        fetch_weekly_player_results(2026, 14, client=client)


def test_fetch_rejects_non_finite_points():
    csv = "player_id,season,week,season_type,fantasy_points_ppr\ngsis-1,2026,14,REG,nan\n"
    client = StubClient(httpx.Response(200, text=csv))
    with pytest.raises(ResultsFeedError, match="non-finite"):
        fetch_weekly_player_results(2026, 14, client=client)


def test_fetch_rejects_duplicate_player_rows_for_target_week():
    csv = (
        "player_id,season,week,season_type,fantasy_points_ppr\\n"
        "gsis-1,2026,14,REG,18.25\\n"
        "gsis-1,2026,14,REG,18.25\\n"
    )
    client = StubClient(httpx.Response(200, text=csv))
    with pytest.raises(ResultsFeedError, match="duplicate player IDs"):
        fetch_weekly_player_results(2026, 14, client=client)


def test_fetch_rejects_incomplete_target_week_rows():
    csv = (
        "player_id,season,week,season_type,fantasy_points_ppr\\n"
        ",2026,14,REG,18.25\\n"
    )
    client = StubClient(httpx.Response(200, text=csv))
    with pytest.raises(ResultsFeedError, match="missing player ID or fantasy points"):
        fetch_weekly_player_results(2026, 14, client=client)


def test_fetch_requires_timezone_aware_retrieval_timestamp():
    client = StubClient(httpx.Response(200, text=""))
    with pytest.raises(ValueError, match="timezone"):
        fetch_weekly_player_results(
            2026, 14, retrieved_at=datetime(2026, 12, 10, 12), client=client
        )
