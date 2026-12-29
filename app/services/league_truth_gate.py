"""League-scoped, fail-closed gate for consequential fantasy decisions.

This module is deliberately pure: callers must supply provider-authenticated snapshots.
It does not treat imported/unverified payloads as authoritative and never executes moves.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from collections.abc import Mapping


class DecisionKind(StrEnum):
    START_SIT = "start_sit"
    ADD_DROP = "add_drop"
    PLAYOFF = "playoff"


class TruthGateStatus(StrEnum):
    ALLOW_FOR_REVIEW = "allow_for_review"
    BLOCKED = "blocked"
    HOLD = "hold"


@dataclass(frozen=True)
class LeagueScope:
    owner_id: str
    provider: str
    sport: str
    league_id: str
    season: int
    team_id: str


@dataclass(frozen=True)
class LeagueTruthSnapshot:
    scope: LeagueScope
    retrieved_at: datetime
    verification_state: str
    complete: bool
    roster_player_ids: frozenset[str]
    available_player_ids: frozenset[str] = frozenset()
    acquisition_states: Mapping[str, str] = field(default_factory=dict)
    # Timestamp for each evidence family; values must be timezone-aware.
    evidence_times: Mapping[str, datetime] = field(default_factory=dict)
    # Canonical player ID -> provider/current status (active, injured_reserve,
    # inactive, bye, unknown). Conflicts are supplied separately.
    player_status: Mapping[str, str] = field(default_factory=dict)
    player_conflicts: frozenset[str] = frozenset()
    all_teams_complete: bool = False
    opponent_roster_complete: bool = False
    standings_complete: bool = False
    schedule_complete: bool = False
    scoring_settings_verified: bool = False


@dataclass(frozen=True)
class DecisionRequest:
    scope: LeagueScope
    kind: DecisionKind
    evaluated_at: datetime
    relevant_player_ids: frozenset[str]
    add_player_id: str | None = None
    drop_player_id: str | None = None
    # A recommendation is not allowed to silently reinterpret a blocked player.
    justified_status_exceptions: frozenset[str] = frozenset()


@dataclass(frozen=True)
class TruthGateResult:
    status: TruthGateStatus
    reason_codes: tuple[str, ...]
    checked_at: datetime
    snapshot_id: str | None


DEFAULT_MAX_AGE = {
    "roster": timedelta(minutes=15),
    "availability": timedelta(minutes=15),
    "settings": timedelta(hours=24),
    "player_news": timedelta(minutes=15),
    "matchup": timedelta(minutes=60),
    "opponent_roster": timedelta(minutes=60),
    "standings": timedelta(minutes=60),
    "schedule": timedelta(hours=24),
}


def _aware(value: datetime) -> bool:
    return value.tzinfo is not None and value.utcoffset() is not None


def _snapshot_digest(snapshot: LeagueTruthSnapshot) -> str:
    payload = {
        "scope": asdict(snapshot.scope),
        "retrieved_at": snapshot.retrieved_at.isoformat(),
        "verification_state": snapshot.verification_state,
        "complete": snapshot.complete,
        "roster_player_ids": sorted(snapshot.roster_player_ids),
        "available_player_ids": sorted(snapshot.available_player_ids),
        "acquisition_states": dict(sorted(snapshot.acquisition_states.items())),
        "evidence_times": {
            key: value.isoformat() for key, value in sorted(snapshot.evidence_times.items())
        },
        "player_status": dict(sorted(snapshot.player_status.items())),
        "player_conflicts": sorted(snapshot.player_conflicts),
        "all_teams_complete": snapshot.all_teams_complete,
        "opponent_roster_complete": snapshot.opponent_roster_complete,
        "standings_complete": snapshot.standings_complete,
        "schedule_complete": snapshot.schedule_complete,
        "scoring_settings_verified": snapshot.scoring_settings_verified,
    }
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


def evaluate_league_truth(
    snapshot: LeagueTruthSnapshot,
    request: DecisionRequest,
    *,
    max_age: Mapping[str, timedelta] | None = None,
) -> TruthGateResult:
    """Validate scope, freshness, completeness, membership and transaction facts.

    ALLOW_FOR_REVIEW authorizes analysis only. It never authorizes an automated move.
    """
    now = request.evaluated_at
    if not _aware(now):
        raise ValueError("evaluated_at must include timezone information")
    now = now.astimezone(UTC)
    reasons: list[str] = []

    if not _aware(snapshot.retrieved_at):
        reasons.append("SNAPSHOT_TIMESTAMP_NAIVE")
    elif snapshot.retrieved_at.astimezone(UTC) > now:
        reasons.append("SNAPSHOT_FROM_FUTURE")

    for field_name in ("owner_id", "provider", "sport", "league_id", "team_id"):
        left = getattr(snapshot.scope, field_name)
        right = getattr(request.scope, field_name)
        if not left or not right:
            reasons.append(f"SCOPE_IDENTITY_MISSING_{field_name.upper()}")
        elif left != right:
            reasons.append(f"SCOPE_MISMATCH_{field_name.upper()}")
    if snapshot.scope.season < 1 or request.scope.season < 1:
        reasons.append("SCOPE_SEASON_INVALID")
    elif snapshot.scope.season != request.scope.season:
        reasons.append("SCOPE_MISMATCH_SEASON")

    if snapshot.verification_state != "provider_verified":
        reasons.append("SNAPSHOT_NOT_PROVIDER_VERIFIED")
    if not snapshot.complete:
        reasons.append("ROSTER_SNAPSHOT_INCOMPLETE")

    limits = dict(DEFAULT_MAX_AGE)
    if max_age:
        limits.update(max_age)

    required = ["roster", "settings", "player_news"]
    if request.kind == DecisionKind.ADD_DROP:
        required.append("availability")
    if request.kind == DecisionKind.PLAYOFF:
        required.extend(["matchup", "opponent_roster", "standings", "schedule"])

    for category in required:
        timestamp = snapshot.evidence_times.get(category)
        if timestamp is None:
            reasons.append(f"MISSING_{category.upper()}_TIMESTAMP")
            continue
        if not _aware(timestamp):
            reasons.append(f"NAIVE_{category.upper()}_TIMESTAMP")
            continue
        age = now - timestamp.astimezone(UTC)
        if age < timedelta(0):
            reasons.append(f"FUTURE_{category.upper()}_EVIDENCE")
        elif age > limits[category]:
            reasons.append(f"STALE_{category.upper()}_EVIDENCE")

    if not snapshot.scoring_settings_verified:
        reasons.append("SCORING_SETTINGS_UNVERIFIED")
    if request.kind == DecisionKind.PLAYOFF:
        for key, complete in (
            ("ALL_TEAMS", snapshot.all_teams_complete),
            ("OPPONENT_ROSTER", snapshot.opponent_roster_complete),
            ("STANDINGS", snapshot.standings_complete),
            ("SCHEDULE", snapshot.schedule_complete),
        ):
            if not complete:
                reasons.append(f"{key}_INCOMPLETE")

    for player_id in sorted(request.relevant_player_ids):
        if player_id in snapshot.player_conflicts:
            reasons.append(f"PLAYER_EVIDENCE_CONFLICT_{player_id}")
        status = snapshot.player_status.get(player_id, "unknown").lower()
        if status == "unknown":
            reasons.append(f"PLAYER_STATUS_UNKNOWN_{player_id}")
        elif status in {"injured_reserve", "inactive", "bye"} and (
            player_id not in request.justified_status_exceptions
        ):
            reasons.append(f"PLAYER_NOT_STARTABLE_{player_id}_{status.upper()}")

    if request.kind == DecisionKind.ADD_DROP:
        if not request.add_player_id or not request.drop_player_id:
            reasons.append("ADD_DROP_IDS_REQUIRED")
        else:
            if request.add_player_id not in request.relevant_player_ids:
                reasons.append("ADD_PLAYER_MISSING_FROM_DECISION_EVIDENCE")
            if request.drop_player_id not in request.relevant_player_ids:
                reasons.append("DROP_PLAYER_MISSING_FROM_DECISION_EVIDENCE")
            if request.add_player_id not in snapshot.available_player_ids:
                reasons.append("ADD_PLAYER_NOT_IN_SAME_LEAGUE_AVAILABLE_POOL")
            state = snapshot.acquisition_states.get(request.add_player_id, "unknown").lower()
            if state not in {"free_agent", "waivers"}:
                reasons.append("ADD_PLAYER_ACQUISITION_STATE_UNKNOWN_OR_INVALID")
            if request.drop_player_id not in snapshot.roster_player_ids:
                reasons.append("DROP_PLAYER_NOT_ON_CURRENT_USER_ROSTER")
            if request.add_player_id in snapshot.roster_player_ids:
                reasons.append("ADD_PLAYER_ALREADY_ROSTERED")
    elif request.add_player_id is not None or request.drop_player_id is not None:
        reasons.append("TRANSACTION_FIELDS_ON_NON_TRANSACTION_DECISION")

    # Independent consistency pass: every decision-relevant player must be grounded
    # in this league's roster or (for add/drop) this league's available pool.
    for player_id in sorted(request.relevant_player_ids):
        known_here = player_id in snapshot.roster_player_ids
        if request.kind == DecisionKind.ADD_DROP:
            known_here = known_here or player_id in snapshot.available_player_ids
        if not known_here:
            reasons.append(f"PLAYER_NOT_IN_DECISION_SNAPSHOT_{player_id}")

    digest = _snapshot_digest(snapshot) if not reasons else None
    return TruthGateResult(
        status=TruthGateStatus.BLOCKED if reasons else TruthGateStatus.ALLOW_FOR_REVIEW,
        reason_codes=tuple(dict.fromkeys(reasons)),
        checked_at=now,
        snapshot_id=digest,
    )
