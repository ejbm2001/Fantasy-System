"""Opponent-aware playoff roster-asset preservation and transaction timing.

This module recommends when a roster spot should be opened. It does not execute
transactions. It treats a useful released player as both future roster value and
a potential opponent upgrade, and delays release until the latest safe time when
doing so does not materially jeopardize the desired acquisition.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from math import isfinite


def _aware(value: datetime, name: str) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{name} must be timezone-aware")
    return value


@dataclass(frozen=True)
class OpponentNeed:
    team_id: str
    eligible_position: str
    projected_points_gain: float
    probability_claimed: float
    evidence_verified: bool = True


@dataclass(frozen=True)
class RosterAsset:
    player_id: str
    name: str
    eligible_positions: tuple[str, ...]
    remaining_week_value: float
    future_week_value: float
    opponent_needs: tuple[OpponentNeed, ...] = ()
    locked_at: datetime | None = None
    protected: bool = False


@dataclass(frozen=True)
class AcquisitionWindow:
    target_player_id: str
    target_name: str
    target_position: str
    target_expected_gain: float
    acquisition_method: str
    now: datetime
    acquisition_deadline: datetime
    transaction_cutoff: datetime
    target_kickoff: datetime | None = None
    waiver_process_at: datetime | None = None
    roster_spot_available: bool = False
    conditional_drop_supported: bool = False
    safety_buffer: timedelta = timedelta(minutes=20)
    acquisition_loss_risk_per_hour: float = 0.0


def evaluate_playoff_drop_timing(
    asset: RosterAsset,
    window: AcquisitionWindow,
) -> dict:
    """Return a conservative, opponent-aware drop timing recommendation.

    Values are expected fantasy-point equivalents supplied by upstream, verified
    league/player analysis. Unknown opponent evidence is never treated as fact.
    """
    now = _aware(window.now, "now")
    deadline = _aware(window.acquisition_deadline, "acquisition_deadline")
    cutoff = _aware(window.transaction_cutoff, "transaction_cutoff")
    if window.target_kickoff is not None:
        _aware(window.target_kickoff, "target_kickoff")
    if window.waiver_process_at is not None:
        _aware(window.waiver_process_at, "waiver_process_at")
    if asset.locked_at is not None:
        _aware(asset.locked_at, "asset.locked_at")

    numeric_values = (
        asset.remaining_week_value, asset.future_week_value,
        window.target_expected_gain, window.acquisition_loss_risk_per_hour,
    )
    if any(not isfinite(value) or value < 0 for value in numeric_values):
        raise ValueError("player values and acquisition risk must be finite and non-negative")
    if any(not 0 <= need.probability_claimed <= 1
           or not isfinite(need.probability_claimed)
           or not isfinite(need.projected_points_gain)
           or need.projected_points_gain < 0
           for need in asset.opponent_needs):
        raise ValueError("opponent claim probabilities and projected gains are invalid")
    if window.acquisition_method not in {"free_agent", "waiver", "conditional_waiver", "trade"}:
        raise ValueError("unsupported acquisition method")
    if deadline < now or cutoff < now:
        return {
            "status": "blocked",
            "decision": "do_not_drop",
            "reason": "acquisition deadline or transaction cutoff has already passed",
            "execution": "not_performed",
        }
    if asset.protected:
        return {
            "status": "evaluated",
            "decision": "preserve_asset",
            "drop_time": None,
            "reason": "asset is explicitly protected by roster policy",
            "execution": "not_performed",
        }

    opponent_threats = [
        {
            "team_id": need.team_id,
            "eligible_position": need.eligible_position,
            "expected_opponent_gain": round(
                need.projected_points_gain * need.probability_claimed, 3
            ),
            "probability_claimed": need.probability_claimed,
        }
        for need in asset.opponent_needs
        if need.evidence_verified
    ]
    opponent_denial_value = max(
        (item["expected_opponent_gain"] for item in opponent_threats),
        default=0.0,
    )
    retained_asset_value = asset.remaining_week_value + asset.future_week_value
    total_preservation_value = retained_asset_value + opponent_denial_value

    if window.roster_spot_available:
        return {
            "status": "evaluated",
            "decision": "keep_asset_and_add_without_drop",
            "drop_time": None,
            "retained_asset_value": round(retained_asset_value, 3),
            "opponent_denial_value": round(opponent_denial_value, 3),
            "opponent_threats": opponent_threats,
            "reason": "an open roster spot exists; releasing an asset is unnecessary",
            "execution": "not_performed",
        }

    safe_deadlines = [deadline, cutoff]
    if window.target_kickoff is not None:
        safe_deadlines.append(window.target_kickoff)
    if asset.locked_at is not None:
        safe_deadlines.append(asset.locked_at)
    if window.waiver_process_at is not None:
        safe_deadlines.append(window.waiver_process_at)
    latest_safe_time = min(safe_deadlines) - window.safety_buffer
    if latest_safe_time < now:
        latest_safe_time = now

    if window.conditional_drop_supported and window.acquisition_method in {
        "waiver", "conditional_waiver"
    }:
        return {
            "status": "evaluated",
            "decision": "submit_conditional_claim_keep_asset_until_claim_processes",
            "drop_time": (
                window.waiver_process_at.isoformat()
                if window.waiver_process_at else None
            ),
            "retained_asset_value": round(retained_asset_value, 3),
            "opponent_denial_value": round(opponent_denial_value, 3),
            "opponent_threats": opponent_threats,
            "reason": "use provider-supported conditional drop so the asset is released only if the claim succeeds",
            "execution": "not_performed",
        }

    hours_until_safe_time = max(
        0.0, (latest_safe_time - now).total_seconds() / 3600
    )
    expected_wait_risk = window.acquisition_loss_risk_per_hour * hours_until_safe_time
    if total_preservation_value >= expected_wait_risk:
        decision = "wait_until_latest_safe_drop_time"
        reason = (
            "preserving the roster asset and denying its opponent value outweighs "
            "the modeled risk of waiting; release only at the latest safe point"
        )
    else:
        decision = "drop_now_if_target_is_confirmed_available"
        reason = (
            "the modeled risk of losing the acquisition before the safe deadline "
            "exceeds the retained and opponent-denial value"
        )

    return {
        "status": "evaluated",
        "decision": decision,
        "drop_time": latest_safe_time.isoformat(),
        "latest_safe_drop_time": latest_safe_time.isoformat(),
        "retained_asset_value": round(retained_asset_value, 3),
        "opponent_denial_value": round(opponent_denial_value, 3),
        "opponent_threats": opponent_threats,
        "expected_wait_acquisition_risk": round(expected_wait_risk, 3),
        "reason": reason,
        "guardrails": [
            "Do not release a player while a conditional claim can preserve the player until claim success.",
            "Do not assume a released player is available to an opponent without current league roster evidence.",
            "Only verified opponent roster needs contribute to opponent-denial value.",
            "A drop must occur before the earliest applicable acquisition, transaction, player-lock or roster-asset lock deadline.",
            "Recheck target availability and opponent rosters immediately before a delayed drop.",
            "Never drop an asset solely because its one-week projection is the lowest on the roster.",
            "This is a recommendation only; no transaction is executed.",
        ],
        "execution": "not_performed",
    }
