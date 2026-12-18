from datetime import UTC, datetime, timedelta

import pytest

from app.services.nfl_provider_contract import NFLProviderAdapter
from app.services.gridiron_projection_adapter import (
    GridIronNormalizationError,
    GridIronProjectionAdapter,
    normalize_gridiron_projections,
)


NOW = datetime(2026, 12, 17, 19, tzinfo=UTC)


def projection_row(espn_id=123, points=15.25, as_of="2026-12-17T18:00:00Z"):
    return {
        "player_id": "Test Player#WR",
        "espn_player_id": espn_id,
        "gridiron_projection": {
            "projected_points": points,
            "as_of": as_of,
            "kickoff_utc": "2026-12-20T18:00:00Z",
            "model_version": "gridiron-v1.2",
        },
    }


@pytest.mark.parametrize(
    ("scoring", "expected"),
    [("ppr", "ppr"), ("half", "half_ppr"), ("standard", "non_ppr")],
)
def test_normalizes_projection_scope_points_and_timestamps(scoring, expected):
    normalized, unresolved = normalize_gridiron_projections(
        [projection_row()],
        season=2026,
        season_type="REG",
        week=16,
        scoring=scoring,
        retrieved_at=NOW,
        canonical_player_by_espn_id={123: "nfl:player:123"},
    )
    assert unresolved == []
    assert len(normalized) == 1
    item = normalized[0]
    assert item.canonical_player_id == "nfl:player:123"
    assert item.provider_record_id.startswith("projection:2026REG:16:espn:123:rev:")
    assert len(item.provider_record_id) == len("projection:2026REG:16:espn:123:rev:") + 16
    assert item.scoring_format == expected
    assert str(item.projected_points) == "15.25"
    assert item.published_at == datetime(2026, 12, 17, 18, tzinfo=UTC)
    assert item.retrieved_at == NOW
    assert item.kickoff_at == datetime(2026, 12, 20, 18, tzinfo=UTC)
    assert item.provider_version == "gridiron-v1.2"


def test_unmapped_and_missing_ids_are_quarantined_not_fuzzy_matched():
    normalized, unresolved = normalize_gridiron_projections(
        [projection_row(999), {"player_name": "Test Player", "gridiron_projection": {}}],
        season=2026,
        season_type="REG",
        week=16,
        scoring="ppr",
        retrieved_at=NOW,
        canonical_player_by_espn_id={123: "nfl:player:123"},
    )
    assert normalized == []
    assert [row["reason"] for row in unresolved] == [
        "unmapped_espn_player_id",
        "missing_or_invalid_espn_player_id",
    ]


@pytest.mark.parametrize(
    "bad_projection",
    [
        {"projected_points": True, "as_of": "2026-12-17T18:00:00Z", "kickoff_utc": "2026-12-20T18:00:00Z"},
        {"projected_points": "NaN", "as_of": "2026-12-17T18:00:00Z", "kickoff_utc": "2026-12-20T18:00:00Z"},
        {"projected_points": -1, "as_of": "2026-12-17T18:00:00Z", "kickoff_utc": "2026-12-20T18:00:00Z"},
        {"projected_points": 10, "as_of": "2026-12-17T18:00:00Z"},
        {"projected_points": 10, "as_of": "2026-12-17T18:00:00", "kickoff_utc": "2026-12-20T18:00:00Z"},
    ],
)
def test_rejects_invalid_projection_data(bad_projection):
    row = projection_row()
    row["gridiron_projection"] = bad_projection
    with pytest.raises(GridIronNormalizationError):
        normalize_gridiron_projections(
            [row],
            season=2026,
            season_type="REG",
            week=16,
            scoring="ppr",
            retrieved_at=NOW,
            canonical_player_by_espn_id={123: "nfl:player:123"},
        )


def test_rejects_duplicate_provider_identity_and_postseason():
    with pytest.raises(GridIronNormalizationError, match="duplicate"):
        normalize_gridiron_projections(
            [projection_row(), projection_row()],
            season=2026,
            season_type="REG",
            week=16,
            scoring="ppr",
            retrieved_at=NOW,
            canonical_player_by_espn_id={123: "nfl:player:123"},
        )
    with pytest.raises(GridIronNormalizationError, match="REG only"):
        normalize_gridiron_projections(
            [projection_row()],
            season=2026,
            season_type="POST",
            week=19,
            scoring="ppr",
            retrieved_at=NOW,
            canonical_player_by_espn_id={123: "nfl:player:123"},
        )


def test_adapter_declares_projection_only_capabilities_and_requires_crosswalk():
    class FakeClient:
        def fetch_weekly_projections(self, week, **kwargs):
            assert week == 16
            assert kwargs == {"season": 2026, "scoring": "half", "source": "gridiron"}
            return [projection_row()]

    adapter = GridIronProjectionAdapter(
        FakeClient(), canonical_player_by_espn_id={123: "nfl:player:123"}
    )
    assert isinstance(adapter, NFLProviderAdapter)
    assert adapter.capabilities.supports_projections is True
    assert adapter.capabilities.supports_schedule is False
    assert adapter.capabilities.supports_results is False
    normalized = adapter.fetch_projections(
        season=2026,
        season_type="REG",
        week=16,
        scoring_format="half_ppr",
    )
    assert len(normalized) == 1
    assert adapter.last_unresolved_records == []



def test_distinct_published_revisions_receive_distinct_stable_provider_record_ids():
    first, _ = normalize_gridiron_projections(
        [projection_row(as_of="2026-12-17T18:00:00Z")],
        season=2026,
        season_type="REG",
        week=16,
        scoring="ppr",
        retrieved_at=NOW,
        canonical_player_by_espn_id={123: "nfl:player:123"},
    )
    revised, _ = normalize_gridiron_projections(
        [projection_row(points=18.5, as_of="2026-12-17T18:15:00Z")],
        season=2026,
        season_type="REG",
        week=16,
        scoring="ppr",
        retrieved_at=NOW,
        canonical_player_by_espn_id={123: "nfl:player:123"},
    )
    repeated, _ = normalize_gridiron_projections(
        [projection_row(as_of="2026-12-17T18:00:00Z")],
        season=2026,
        season_type="REG",
        week=16,
        scoring="ppr",
        retrieved_at=NOW + timedelta(minutes=5),
        canonical_player_by_espn_id={123: "nfl:player:123"},
    )

    assert first[0].provider_record_id != revised[0].provider_record_id
    assert first[0].provider_record_id == repeated[0].provider_record_id



def test_same_publication_has_distinct_record_ids_for_different_scoring_formats():
    ppr, _ = normalize_gridiron_projections(
        [projection_row()],
        season=2026,
        season_type="REG",
        week=16,
        scoring="ppr",
        retrieved_at=NOW,
        canonical_player_by_espn_id={123: "nfl:player:123"},
    )
    half_ppr, _ = normalize_gridiron_projections(
        [projection_row()],
        season=2026,
        season_type="REG",
        week=16,
        scoring="half",
        retrieved_at=NOW,
        canonical_player_by_espn_id={123: "nfl:player:123"},
    )

    assert ppr[0].provider_record_id != half_ppr[0].provider_record_id
