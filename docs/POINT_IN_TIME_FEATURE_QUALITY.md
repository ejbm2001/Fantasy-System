# D.N.A. Point-in-Time Feature Quality Contract

## Purpose

Every model feature must pass a common evidence gate before it can influence a forecast. This first implementation is a deterministic Python validation primitive; it is not yet wired to live provider ingestion or production model inference.

## Required provenance

Each feature record carries:
- Canonical entity ID and entity type.
- Feature name and finite numeric value.
- Source observation timestamp and system ingestion timestamp, both timezone-aware.
- Source name and source record ID.
- Season and week.
- Exact league ID and scoring-format scope.

The ingestion timestamp may not precede the observation timestamp. Missing provenance is a construction-time error.

## Eligibility rules

For a specific forecast cutoff and league context, evidence is rejected when:
- The source observation or ingestion occurred after the cutoff.
- League ID or scoring format does not exactly match.
- Season does not match or feature week is later than the target week.
- The source is not in a configured allowlist.
- A configured feature-specific freshness limit is exceeded.
- A required feature is absent after validation.

Freshness is calculated from observation time, not ingestion time. No configured maximum age means no age-based rejection; it does not mean the evidence is guaranteed fresh. An empty evidence batch is never eligible. Callers must declare required features for each model/decision context; missing ones remain explicit and block eligibility.

## Conflict handling

Records are grouped by canonical entity ID and feature name within the supplied decision context. If valid records disagree, every record in that group is quarantined with `conflicting_source_values`. D.N.A. does not silently average conflicting sources. Identical duplicate values are reduced to one record, preferring the latest observation and ingestion timestamps.

Source authority and arbitration are deliberately not inferred by this first version. A later source registry may define validated source precedence, but it must be tested and auditable.

## Integration contract

Model adapters must call `validate_feature_evidence` before feature transformation or inference and must only consume `report.accepted`. Rejected evidence and reason codes should be retained in the forecast audit record. If required evidence is missing, the downstream decision gate must mark it unknown rather than impute a factual status.

## Current scope and limitations

- Numeric features only in this first implementation.
- Exact single-league/single-scoring-context validation per call.
- Conflict groups use entity ID + feature name; upstream callers must submit one forecast context at a time.
- The gate does not fetch, authenticate or verify provider data itself.
- It does not yet enforce source signatures, entity crosswalks, or database persistence.
- It is not yet connected to the live production orchestrator.

## Acceptance tests

Tests cover pre-cutoff observation and ingestion, timezone awareness, freshness, source allowlists, exact league/scoring scope, season/week boundaries, duplicate handling, conflicting sources, finite values, missing required features, empty batches and rejection reporting.

## Promotion rule

No model may consume a feature unless it passes this contract. No new feature is considered predictive until it also passes point-in-time backtesting, feature ablation and untouched holdout evaluation.
