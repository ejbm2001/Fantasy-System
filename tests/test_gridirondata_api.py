from datetime import UTC, datetime

import httpx
import pytest

from app.services.gridirondata_api import GridIronDataClient, GridIronDataError

NOW = datetime(2026, 12, 17, 16, tzinfo=UTC)


def payload():
    return {
        "season": 2026,
        "week": 16,
        "projections": [
            {
                "player_id": "Test Player#WR",
                "projected_points": 99.0,
                "gridiron_projection": {
                    "projected_points": 14.5,
                    "model_version": "gridiron-v1.2",
                    "as_of": "2026-12-17T12:00:00Z",
                    "kickoff_utc": "2026-12-20T18:00:00Z",
                },
            },
            {
                "player_id": "Unknown Player#RB",
                "gridiron_projection": {
                    "projected_points": 8,
                    "model_version": "gridiron-v1.2",
                    "as_of": "2026-12-17T12:00:00Z",
                },
            },
        ],
    }


def test_client_requests_gridiron_model_endpoint_with_api_key():
    seen = {}

    def handler(request):
        seen["url"] = str(request.url)
        seen["key"] = request.headers.get("x-api-key")
        return httpx.Response(200, json=payload())

    client = GridIronDataClient(
        "private-test-key", transport=httpx.MockTransport(handler)
    )
    result = client.fetch_projection_payload(
        season=2026, week=16, scoring_format="half_ppr"
    )
    assert result["week"] == 16
    assert "source=gridiron" in seen["url"]
    assert "scoring=half" in seen["url"]
    assert seen["key"] == "private-test-key"
    assert "private-test-key" not in seen["url"]


def test_normalizer_uses_explicit_crosswalk_and_vendor_model_not_consensus():
    rows = GridIronDataClient.normalize_projections(
        payload(),
        canonical_player_ids={"Test Player#WR": "nfl:player:123"},
        season=2026,
        week=16,
        season_type="REG",
        scoring_format="half_ppr",
        retrieved_at=NOW,
    )
    assert len(rows) == 1
    assert rows[0].canonical_player_id == "nfl:player:123"
    assert rows[0].projected_points == 14.5
    assert rows[0].provider_record_id == "projection:2026REG:16:Test Player#WR"
    assert rows[0].provider_version == "gridiron-v1.2"
    assert rows[0].kickoff_at == datetime(2026, 12, 20, 18, tzinfo=UTC)


def test_normalizer_rejects_missing_provenance_and_naive_timestamps():
    bad = payload()
    bad["projections"][0]["gridiron_projection"]["as_of"] = "2026-12-17T12:00:00"
    with pytest.raises(ValueError, match="timezone"):
        GridIronDataClient.normalize_projections(
            bad,
            canonical_player_ids={"Test Player#WR": "nfl:player:123"},
            season=2026,
            week=16,
            season_type="REG",
            scoring_format="ppr",
            retrieved_at=NOW,
        )


def test_client_rejects_custom_scoring_and_provider_errors_without_body_leak():
    client = GridIronDataClient(
        "private-test-key",
        transport=httpx.MockTransport(
            lambda request: httpx.Response(403, json={"secret": "must-not-leak"})
        ),
    )
    with pytest.raises(ValueError, match="custom scoring"):
        client.fetch_projection_payload(
            season=2026, week=16, scoring_format="custom"
        )
    with pytest.raises(GridIronDataError, match="HTTP 403") as error:
        client.fetch_projection_payload(
            season=2026, week=16, scoring_format="ppr"
        )
    assert "must-not-leak" not in str(error.value)
    assert "private-test-key" not in str(error.value)


def test_client_rejects_response_scope_mismatch():
    def handler(request):
        wrong = payload()
        wrong["week"] = 15
        return httpx.Response(200, json=wrong)

    client = GridIronDataClient("key", transport=httpx.MockTransport(handler))
    with pytest.raises(GridIronDataError, match="season/week"):
        client.fetch_projection_payload(
            season=2026, week=16, scoring_format="ppr"
        )
