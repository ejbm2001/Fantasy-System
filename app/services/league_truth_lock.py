"""Fail-closed league context gate for consequential fantasy decisions.

This module is deliberately provider-agnostic and does not fetch data or make
recommendations. Callers must supply fresh, provenance-bearing evidence.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from typing import Any, Mapping


class TruthGateStatus(str, Enum):
    ALLOW = "allow"
    BLOCK = "block"


REQUIRED_FIELDS = (
    "league_identity",
    "team_identity",
    "scoring_settings",
    "roster",
    "opponent",
    "availability",
)

DEFAULT_MAX_AGE = {
    "league_identity": timedelta(hours=24),
    "team_identity": timedelta(hours=24),
    "scoring_settings": timedelta(hours=24),
    "roster": timedelta(minutes=30),
    "opponent": timedelta(minutes=30),
    "availability": timedelta(minutes=15),
}


@dataclass(frozen=True)
class LeagueTruthRequest:
    league_id: str
    team_id: str
    season: int
    as_of: datetime
    max_age_by_field: Mapping[str, timedelta] = field(default_factory=dict)


@dataclass(frozen=True)
class TruthEvidence:
    field: str
    value: Any
    state: str
    source: str
    retrieved_at: datetime
    league_id: str
    team_id: str
    season: int


@dataclass(frozen=True)
class LeagueTruthAssessment:
    status: TruthGateStatus
    verified_fields: tuple[str, ...]
    missing_fields: tuple[str, ...]
    blocked_reasons: tuple[str, ...]
    provenance: tuple[tuple[str, str, str], ...]

    @property
    def may_make_consequential_decision(self) -> bool:
        return self.status is TruthGateStatus.ALLOW


def _aware(value: datetime) -> bool:
    return value.tzinfo is not None and value.utcoffset() is not None


def _empty(value: Any) -> bool:
    return value is None or value == "" or value == {} or value == []


def evaluate_league_truth(
    request: LeagueTruthRequest,
    evidence: list[TruthEvidence] | tuple[TruthEvidence, ...],
) -> LeagueTruthAssessment:
    """Allow only when every required fact is fresh, verified, and correctly scoped."""
    if not request.league_id.strip() or not request.team_id.strip():
        raise ValueError("league_id and team_id must be non-empty")
    if request.season < 2000:
        raise ValueError("season must be a valid NFL season")
    if not _aware(request.as_of):
        raise ValueError("as_of must be timezone-aware")

    grouped: dict[str, list[TruthEvidence]] = {}
    for item in evidence:
        if item.field not in REQUIRED_FIELDS:
            continue
        if not _aware(item.retrieved_at):
            raise ValueError("evidence timestamps must be timezone-aware")
        grouped.setdefault(item.field, []).append(item)

    verified: list[str] = []
    missing: list[str] = []
    reasons: list[str] = []
    provenance: list[tuple[str, str, str]] = []

    for name in REQUIRED_FIELDS:
        claims = grouped.get(name, [])
        if not claims:
            missing.append(name)
            reasons.append(f"{name}: missing")
            continue
        if len(claims) != 1:
            reasons.append(f"{name}: duplicate claims require conflict review")
            continue

        claim = claims[0]
        if claim.state != "verified":
            reasons.append(f"{name}: evidence state is {claim.state!r}, not verified")
            continue
        if _empty(claim.value):
            reasons.append(f"{name}: verified claim has no usable value")
            continue
        if not claim.source.strip():
            reasons.append(f"{name}: source is missing")
            continue
        if (
            claim.league_id != request.league_id
            or claim.team_id != request.team_id
            or claim.season != request.season
        ):
            reasons.append(f"{name}: league, team, or season scope mismatch")
            continue
        if claim.retrieved_at > request.as_of:
            reasons.append(f"{name}: evidence timestamp is in the future")
            continue

        max_age = request.max_age_by_field.get(name, DEFAULT_MAX_AGE[name])
        if max_age.total_seconds() <= 0:
            raise ValueError(f"max age for {name} must be positive")
        if request.as_of - claim.retrieved_at > max_age:
            reasons.append(f"{name}: evidence is stale")
            continue

        verified.append(name)
        provenance.append((name, claim.source, claim.retrieved_at.isoformat()))

    status = (
        TruthGateStatus.ALLOW
        if len(verified) == len(REQUIRED_FIELDS) and not reasons
        else TruthGateStatus.BLOCK
    )
    return LeagueTruthAssessment(
        status=status,
        verified_fields=tuple(verified),
        missing_fields=tuple(missing),
        blocked_reasons=tuple(reasons),
        provenance=tuple(provenance),
    )
