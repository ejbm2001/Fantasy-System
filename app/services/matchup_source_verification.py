"""Verify generated matchup distributions against the registered source-claim ledger."""
from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import SourceClaimRow, SourceRegistryRow
from app.services.joint_scenario_generator import JointScenarioGenerationRequest


def _utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def verify_joint_environment_claims(
    session: Session,
    generation_request: JointScenarioGenerationRequest,
    *,
    matchup_subject_id: str,
    now: datetime,
) -> list[dict]:
    """Require each environment distribution to match a registered projection claim."""
    checked_at = _utc(now)
    verified = []
    for environment in generation_request.environments:
        claim = session.get(SourceClaimRow, environment.source_record_id)
        if (
            claim is None
            or claim.source_key != environment.source
            or claim.subject_type != "league_matchup"
            or claim.subject_id != matchup_subject_id
            or claim.claim_type != "joint_scenario_distribution"
            or claim.evidence_class != "projection"
        ):
            raise PermissionError("joint environment does not resolve to a registered matchup projection claim")
        registry = session.scalar(select(SourceRegistryRow).where(
            SourceRegistryRow.provider_key == claim.source_key
        ))
        if (
            registry is None
            or not registry.enabled
            or "joint_scenario_distribution" not in registry.supported_categories
        ):
            raise PermissionError("joint environment projection source is not enabled")
        captured_at = _utc(claim.captured_at)
        retrieved_at = _utc(environment.retrieved_at)
        if (
            captured_at > checked_at
            or checked_at - captured_at > timedelta(hours=6)
            or abs((captured_at - retrieved_at).total_seconds()) > 1
        ):
            raise PermissionError("joint environment source claim is stale or timestamp-mismatched")
        metadata = claim.metadata_json or {}
        if metadata.get("model_version") != environment.model_version:
            raise PermissionError("joint environment model version does not match its source claim")
        recorded_confidence = metadata.get("confidence")
        if (
            isinstance(recorded_confidence, bool)
            or not isinstance(recorded_confidence, (int, float))
            or abs(float(recorded_confidence) - environment.confidence) > 1e-6
        ):
            raise PermissionError("joint environment confidence does not match its source claim")
        recorded_probability = metadata.get("environment_probability")
        if (
            isinstance(recorded_probability, bool)
            or not isinstance(recorded_probability, (int, float))
            or abs(float(recorded_probability) - environment.probability) > 1e-6
        ):
            raise PermissionError("joint environment probability does not match its source claim")
        digest = None
        joint_digest = None
        if environment.player_outcomes:
            digest = hashlib.sha256(
                json.dumps(
                    environment.player_outcomes,
                    sort_keys=True,
                    separators=(",", ":"),
                    allow_nan=False,
                ).encode("utf-8")
            ).hexdigest()
            if metadata.get("distribution_sha256") != digest:
                raise PermissionError("joint player outcome distribution does not match its source claim")
        if environment.joint_outcome_samples:
            joint_digest = hashlib.sha256(
                json.dumps(
                    environment.joint_outcome_samples,
                    sort_keys=True,
                    separators=(",", ":"),
                    allow_nan=False,
                ).encode("utf-8")
            ).hexdigest()
            if metadata.get("joint_distribution_sha256") != joint_digest:
                raise PermissionError("joint player outcome samples do not match their source claim")
        if digest is None and joint_digest is None:
            raise PermissionError("joint environment claim has no verifiable outcome distribution")
        verified.append({
            "source": claim.source_key,
            "source_record_id": claim.id,
            "model_version": environment.model_version,
            "retrieved_at": captured_at.isoformat(),
            "environment_probability": environment.probability,
            "distribution_sha256": digest,
            "joint_distribution_sha256": joint_digest,
        })
    return verified
