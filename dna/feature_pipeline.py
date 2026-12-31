"""Mandatory source-policy gate at the feature transformation/inference boundary.

This is an adapter contract, not a provider connection or production route.
Callers must supply the exact decision scope and a configured SourceRegistry.
"""
from __future__ import annotations
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any
from .feature_quality import FeatureEvidence
from .source_registry import SourcePolicyReport, SourceRegistry

@dataclass(frozen=True)
class InferenceOutcome:
    status: str
    model_version: str
    policy_report: SourcePolicyReport
    prediction: Any = None

def run_gated_inference(
    records: Sequence[FeatureEvidence], *,
    registry: SourceRegistry,
    cutoff: str,
    league_id: str,
    scoring_format: str,
    season: int,
    target_week: int,
    required_features: Sequence[str],
    model_version: str,
    transform: Callable[[tuple[FeatureEvidence, ...]], Any],
    predict: Callable[[Any], Any],
) -> InferenceOutcome:
    """Reject the batch before transform/predict unless every gate passes.

    Rejected evidence is never passed to feature transformation. Exceptions
    from transform or predict intentionally propagate to operational handling.
    """
    if not model_version.strip():
        raise ValueError("model_version is required for auditable inference")
    report = registry.validate(
        records, cutoff=cutoff, league_id=league_id, scoring_format=scoring_format,
        season=season, target_week=target_week, required_features=required_features,
    )
    if not report.eligible:
        return InferenceOutcome(
            status="blocked_by_evidence_policy", model_version=model_version,
            policy_report=report, prediction=None,
        )
    features = transform(report.gate.accepted)
    prediction = predict(features)
    return InferenceOutcome(
        status="completed", model_version=model_version,
        policy_report=report, prediction=prediction,
    )
