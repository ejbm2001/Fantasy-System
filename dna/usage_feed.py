"""Provider-neutral, explicitly mapped player-usage feed normalization.

This boundary consumes only a reviewed contract and caller-supplied JSON payload.
It does not assume any vendor's field names or endpoint schema.
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from hashlib import sha256
import json
import math

from .coaching_usage import USAGE_METRICS, UsageObservation
from .models import EvidenceRecord, EvidenceStatus


def _validated_path(value: object, field: str, *, allow_root: bool = False) -> tuple[str, ...]:
    if allow_root and value == ():
        return ()
    if not isinstance(value, (tuple, list)) or not value or any(
        not isinstance(part, str) or not part.strip() for part in value
    ):
        raise ValueError(f"{field} must be a non-empty path of field names")
    return tuple(value)


@dataclass(frozen=True)
class UsageFeedContract:
    """Field mapping attested against licensed access and a vendor schema."""

    source_name: str
    records_path: tuple[str, ...]
    record_id_path: tuple[str, ...]
    player_name_path: tuple[str, ...]
    team_path: tuple[str, ...]
    game_id_path: tuple[str, ...]
    occurred_at_path: tuple[str, ...]
    observed_at_path: tuple[str, ...]
    metric_paths: Mapping[str, tuple[str, ...]]
    licensed_access_confirmed: bool
    schema_reviewed: bool

    def __post_init__(self) -> None:
        if not self.source_name.strip():
            raise ValueError("source_name is required")
        if self.licensed_access_confirmed is not True:
            raise ValueError("licensed_access_confirmed must be true")
        if self.schema_reviewed is not True:
            raise ValueError("schema_reviewed must be true")
        object.__setattr__(self, "records_path",
                           _validated_path(self.records_path, "records_path", allow_root=True))
        for field in ("record_id_path", "player_name_path", "team_path",
                      "game_id_path", "occurred_at_path", "observed_at_path"):
            object.__setattr__(self, field, _validated_path(getattr(self, field), field))
        if not isinstance(self.metric_paths, Mapping) or not self.metric_paths:
            raise ValueError("metric_paths must map at least one usage metric")
        if set(self.metric_paths) - USAGE_METRICS:
            raise ValueError("metric_paths contains unsupported usage metrics")
        clean_paths = {
            metric: _validated_path(path, f"metric_paths.{metric}")
            for metric, path in self.metric_paths.items()
        }
        object.__setattr__(self, "metric_paths", clean_paths)


@dataclass(frozen=True)
class UsageFeedResult:
    observations: tuple[UsageObservation, ...]
    rejected: tuple[str, ...]
    duplicates_ignored: int


def _at_path(value: object, path: tuple[str, ...]) -> object:
    current = value
    for part in path:
        if not isinstance(current, Mapping) or part not in current:
            raise KeyError("mapped field is missing")
        current = current[part]
    return current


def _required_text(value: object, field: str) -> str:
    if not isinstance(value, (str, int)) or isinstance(value, bool):
        raise ValueError(f"{field} must be a string or integer")
    result = str(value).strip()
    if not result:
        raise ValueError(f"{field} cannot be empty")
    return result


def _timestamp(value: object, field: str) -> datetime:
    if isinstance(value, datetime):
        result = value
    elif isinstance(value, str):
        try:
            result = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError as exc:
            raise ValueError(f"{field} must be an ISO-8601 timestamp") from exc
    else:
        raise ValueError(f"{field} must be a datetime or ISO-8601 string")
    if result.tzinfo is None or result.utcoffset() is None:
        raise ValueError(f"{field} must be timezone-aware")
    return result.astimezone(UTC)


def normalize_usage_payload(
    payload: object,
    *,
    contract: UsageFeedContract,
    retrieved_at: datetime,
    now: datetime,
    max_age: timedelta = timedelta(days=14),
    max_future_skew: timedelta = timedelta(minutes=10),
) -> UsageFeedResult:
    """Normalize one provider payload; reject bad rows without guessing fields."""
    for name, value in (("retrieved_at", retrieved_at), ("now", now)):
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError(f"{name} must be timezone-aware")
    if max_age.total_seconds() < 0 or max_future_skew.total_seconds() < 0:
        raise ValueError("freshness windows cannot be negative")
    now_utc = now.astimezone(UTC)
    retrieved_utc = retrieved_at.astimezone(UTC)
    if retrieved_utc > now_utc + max_future_skew:
        raise ValueError("retrieved_at is implausibly in the future")
    try:
        rows = _at_path(payload, contract.records_path)
    except KeyError as exc:
        raise ValueError("records_path did not resolve in provider payload") from exc
    if not isinstance(rows, list):
        raise ValueError("mapped records value must be an array")

    accepted: list[UsageObservation] = []
    rejected: list[str] = []
    # Pre-scan provider IDs so conflicting duplicates are all rejected rather
    # than accepting whichever copy happens to appear first in the payload.
    fingerprints: dict[str, str] = {}
    conflicting_ids: set[str] = set()
    for candidate in rows:
        if not isinstance(candidate, Mapping):
            continue
        try:
            candidate_id = _required_text(
                _at_path(candidate, contract.record_id_path), "record_id"
            )
            serialized = json.dumps(
                candidate, sort_keys=True, separators=(",", ":"), ensure_ascii=False
            )
        except (KeyError, TypeError, ValueError):
            continue
        fingerprint = sha256(serialized.encode("utf-8")).hexdigest()
        previous = fingerprints.get(candidate_id)
        if previous is not None and previous != fingerprint:
            conflicting_ids.add(candidate_id)
        else:
            fingerprints.setdefault(candidate_id, fingerprint)

    accepted: list[UsageObservation] = []
    rejected: list[str] = []
    seen: set[str] = set()
    duplicates = 0
    for index, row in enumerate(rows):
        try:
            if not isinstance(row, Mapping):
                raise ValueError("record must be an object")
            record_id = _required_text(_at_path(row, contract.record_id_path), "record_id")
            if record_id in conflicting_ids:
                raise ValueError("conflicting duplicate provider record ID")
            if record_id in seen:
                duplicates += 1
                continue
            player = _required_text(_at_path(row, contract.player_name_path), "player_name")
            team = _required_text(_at_path(row, contract.team_path), "team")
            game_id = _required_text(_at_path(row, contract.game_id_path), "game_id")
            occurred = _timestamp(_at_path(row, contract.occurred_at_path), "occurred_at")
            observed = _timestamp(_at_path(row, contract.observed_at_path), "observed_at")
            if occurred > now_utc + max_future_skew:
                raise ValueError("occurred_at is implausibly in the future")
            if observed > retrieved_utc:
                raise ValueError("observed_at cannot be later than retrieved_at")
            if observed > now_utc + max_future_skew:
                raise ValueError("observed_at is implausibly in the future")
            metrics = {}
            for metric, path in contract.metric_paths.items():
                raw = _at_path(row, path)
                if not isinstance(raw, (int, float)) or isinstance(raw, bool):
                    raise ValueError(f"{metric} must be numeric")
                value = float(raw)
                if not math.isfinite(value):
                    raise ValueError(f"{metric} must be finite")
                metrics[metric] = value
            evidence_id = "usage-" + sha256(
                f"{contract.source_name}\x1f{record_id}".encode()
            ).hexdigest()[:24]
            stale = now_utc - observed > max_age
            future_dated = observed > now_utc or retrieved_utc > now_utc
            evidence = EvidenceRecord(
                evidence_id=evidence_id,
                status=(EvidenceStatus.UNKNOWN if stale or future_dated
                        else EvidenceStatus.VERIFIED),
                source=contract.source_name,
                retrieved_at=retrieved_utc,
                statement=f"Provider usage record {record_id} for {player} ({team})",
                observed_at=observed,
            )
            accepted.append(UsageObservation(
                player_name=player,
                team=team,
                game_id=game_id,
                occurred_at=occurred,
                metrics=metrics,
                evidence=evidence,
            ))
            seen.add(record_id)
        except (KeyError, TypeError, ValueError) as exc:
            rejected.append(f"record[{index}]: {exc}")
    return UsageFeedResult(tuple(accepted), tuple(rejected), duplicates)
