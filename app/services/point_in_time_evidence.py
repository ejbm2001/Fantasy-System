"""Point-in-time evidence validation for leakage-safe D.N.A. forecasts.

Every item records when the underlying information was observable and when
D.N.A. retrieved it. Evidence unavailable at forecast issuance is excluded.
This module is pure validation; callers must persist the resulting immutable
snapshot and attach its ID to the forecast record.
"""
from __future__ import annotations

from datetime import UTC, datetime
from hashlib import sha256
import json
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

EvidenceStatus = Literal["verified", "projected", "assumption", "unknown"]
AvailabilityBasis = Literal["source_published_at", "provider_retrieved_at"]


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("point-in-time timestamps must include a timezone")
    return value.astimezone(UTC)


class PointInTimeEvidence(BaseModel):
    """One evidence fact with explicit public-availability and retrieval times."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    evidence_id: str = Field(min_length=1, max_length=200)
    category: str = Field(min_length=1, max_length=100)
    status: EvidenceStatus
    source: str | None = Field(default=None, max_length=200)
    source_record_id: str | None = Field(default=None, max_length=240)
    observed_at: datetime
    available_at: datetime
    availability_basis: AvailabilityBasis = "source_published_at"
    retrieved_at: datetime
    valid_until: datetime | None = None
    value: Any = None
    confidence: float | None = Field(default=None, ge=0, le=1)

    @field_validator("observed_at", "available_at", "retrieved_at", "valid_until")
    @classmethod
    def timestamps_are_aware_utc(cls, value: datetime | None) -> datetime | None:
        return _utc(value) if value is not None else None

    @field_validator("evidence_id", "category", "source", "source_record_id")
    @classmethod
    def strip_text(cls, value: str | None) -> str | None:
        return value.strip() if value is not None else None

    @model_validator(mode="after")
    def validate_provenance(self):
        if self.status in ("verified", "projected") and (
            not self.source or not self.source_record_id
        ):
            raise ValueError("verified/projected evidence requires source and source_record_id")
        if self.observed_at > self.available_at:
            raise ValueError("evidence cannot be publicly available before it is observed")
        if self.retrieved_at < self.available_at:
            raise ValueError("evidence cannot be retrieved before it becomes available")
        if self.valid_until is not None and self.valid_until <= self.available_at:
            raise ValueError("valid_until must be later than available_at")
        return self


def build_point_in_time_snapshot(
    evidence: list[PointInTimeEvidence | dict[str, Any]],
    *,
    issued_at: datetime,
    required_categories: tuple[str, ...] = (),
) -> dict[str, Any]:
    """Build a deterministic evidence snapshot that cannot use future information."""
    cutoff = _utc(issued_at)
    records = [PointInTimeEvidence.model_validate(item) for item in evidence]
    ids = [item.evidence_id for item in records]
    if len(ids) != len(set(ids)):
        raise ValueError("evidence_id values must be unique within a snapshot")

    included: list[dict[str, Any]] = []
    excluded: list[dict[str, str]] = []
    temporal_violation = False
    for item in records:
        reason = None
        if item.available_at > cutoff:
            reason = "not_yet_public_at_forecast_issue"
            temporal_violation = True
        elif item.retrieved_at > cutoff:
            reason = "retrieved_after_forecast_issue"
            temporal_violation = True
        elif item.valid_until is not None and item.valid_until <= cutoff:
            reason = "evidence_expired_before_forecast_issue"
        elif item.status == "unknown":
            reason = "unknown_status_not_eligible_as_evidence"

        if reason:
            excluded.append({"evidence_id": item.evidence_id, "reason": reason})
            continue

        included.append({
            "evidence_id": item.evidence_id,
            "category": item.category,
            "status": item.status,
            "source": item.source,
            "source_record_id": item.source_record_id,
            "observed_at": item.observed_at.isoformat(),
            "available_at": item.available_at.isoformat(),
            "availability_basis": item.availability_basis,
            "retrieved_at": item.retrieved_at.isoformat(),
            "valid_until": item.valid_until.isoformat() if item.valid_until else None,
            "value": item.value,
            "confidence": item.confidence,
        })

    present = {item["category"] for item in included}
    missing = sorted(set(required_categories) - present)
    safe = not temporal_violation
    ready = safe and not missing
    canonical = {
        "issued_at": cutoff.isoformat(),
        "included_evidence": sorted(included, key=lambda item: item["evidence_id"]),
        "excluded_evidence": sorted(excluded, key=lambda item: item["evidence_id"]),
        "required_categories": sorted(set(required_categories)),
        "missing_categories": missing,
        "point_in_time_safe": safe,
    }
    digest = sha256(
        json.dumps(canonical, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")
    ).hexdigest()
    return {
        "snapshot_id": digest,
        **canonical,
        "readiness": "ready_for_review" if ready else "incomplete_or_unsafe",
        "included_count": len(included),
        "excluded_count": len(excluded),
        "guardrails": [
            "Only evidence publicly available and retrieved by issued_at is eligible.",
            "Future-dated evidence is excluded and makes the snapshot unsafe.",
            "Expired and unknown evidence is disclosed but not used as eligible evidence.",
            "The snapshot ID is a SHA-256 digest of the immutable point-in-time contents.",
            "Callers must persist this snapshot append-only and attach snapshot_id to the forecast.",
        ],
    }
