from datetime import datetime, timedelta, timezone

import pytest

from dna.playoff_asset_preservation import (
    AcquisitionWindow,
    OpponentNeed,
    RosterAsset,
    evaluate_playoff_drop_timing,
)

NOW = datetime(2026, 12, 30, 17, 0, tzinfo=timezone.utc)


def asset(**overrides):
    values = {
        "player_id": "saints-dst",
        "name": "Saints D/ST",
        "eligible_positions": ("DEF",),
        "remaining_week_value": 4.0,
        "future_week_value": 2.0,
        "opponent_needs": (
            OpponentNeed("opponent-1", "DEF", 8.0, 0.75, True),
        ),
    }
    values.update(overrides)
    return RosterAsset(**values)


def window(**overrides):
    values = {
        "target_player_id": "te-waiver",
        "target_name": "Waiver TE",
        "target_position": "TE",
        "target_expected_gain": 5.0,
        "acquisition_method": "free_agent",
        "now": NOW,
        "acquisition_deadline": NOW + timedelta(hours=12),
        "transaction_cutoff": NOW + timedelta(hours=10),
        "target_kickoff": NOW + timedelta(hours=9),
        "roster_spot_available": False,
        "safety_buffer": timedelta(minutes=20),
        "acquisition_loss_risk_per_hour": 0.1,
    }
    values.update(overrides)
    return AcquisitionWindow(**values)


def test_open_roster_spot_means_keep_asset_and_add_without_drop():
    result = evaluate_playoff_drop_timing(
        asset(), window(roster_spot_available=True)
    )
    assert result["decision"] == "keep_asset_and_add_without_drop"
    assert result["opponent_denial_value"] == 6.0
    assert result["execution"] == "not_performed"


def test_wait_until_latest_safe_time_when_preservation_value_is_higher():
    result = evaluate_playoff_drop_timing(asset(), window())
    assert result["decision"] == "wait_until_latest_safe_drop_time"
    assert result["latest_safe_drop_time"] == (
        NOW + timedelta(hours=8, minutes=40)
    ).isoformat()
    assert result["opponent_denial_value"] == 6.0
    assert result["opponent_threats"][0]["team_id"] == "opponent-1"


def test_drop_now_when_target_loss_risk_exceeds_asset_and_denial_value():
    result = evaluate_playoff_drop_timing(
        asset(remaining_week_value=0.1, future_week_value=0.0,
              opponent_needs=()),
        window(acquisition_loss_risk_per_hour=10.0),
    )
    assert result["decision"] == "drop_now_if_target_is_confirmed_available"


def test_conditional_waiver_preserves_asset_until_claim_processes():
    process_at = NOW + timedelta(hours=4)
    result = evaluate_playoff_drop_timing(
        asset(),
        window(
            acquisition_method="conditional_waiver",
            conditional_drop_supported=True,
            waiver_process_at=process_at,
        ),
    )
    assert result["decision"] == "submit_conditional_claim_keep_asset_until_claim_processes"
    assert result["drop_time"] == process_at.isoformat()


def test_protected_asset_is_never_recommended_for_drop():
    result = evaluate_playoff_drop_timing(asset(protected=True), window())
    assert result["decision"] == "preserve_asset"
    assert result["drop_time"] is None


def test_unverified_opponent_need_does_not_create_denial_value():
    result = evaluate_playoff_drop_timing(
        asset(opponent_needs=(
            OpponentNeed("opponent-1", "DEF", 8.0, 1.0, False),
        )),
        window(),
    )
    assert result["opponent_denial_value"] == 0.0


def test_naive_timestamps_are_rejected():
    with pytest.raises(ValueError, match="timezone-aware"):
        evaluate_playoff_drop_timing(
            asset(), window(now=datetime(2026, 12, 30, 17, 0))
        )


def test_past_acquisition_deadline_fails_closed():
    result = evaluate_playoff_drop_timing(
        asset(),
        window(acquisition_deadline=NOW - timedelta(minutes=1)),
    )
    assert result["status"] == "blocked"
    assert result["decision"] == "do_not_drop"
