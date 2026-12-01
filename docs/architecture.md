# D.N.A. Architecture Baseline

## Product objective
D.N.A. is a fantasy football decision-support system that optimizes league-specific decisions using verified evidence, not generic projected points alone.

## Initial technical direction
- API: Python 3.11+ and FastAPI.
- Validation: Pydantic.
- Persistence: SQLAlchemy 2.x is selected as the ORM; migrations and production database selection are not implemented.
- Tests: pytest and FastAPI TestClient.
- Quality: Ruff.
- SQLite is a local development default only, not a production database decision.

## Intended service boundaries
1. Ingestion adapters — provider-specific collection and normalization.
2. Canonical football data — players, teams, games, transactions, injuries, usage and statistics.
3. League truth — isolated league configuration, roster, scoring and transaction state.
4. Evidence and integrity — provenance, freshness, confidence, conflicts and validation.
5. Decision engine — projections, matchup analysis, roster optimization and win probability.
6. Proof engine — immutable prediction records, outcomes, calibration and regression analysis.
7. API and user experience — authenticated access and explainable recommendations.

## Non-negotiable design rules
- Keep each user's leagues isolated by provider and league identity.
- Store source, provider identifier, retrieval timestamp and evidence status for externally sourced facts.
- Distinguish verified, inferred and unknown values.
- Never silently resolve conflicting identity, injury, transaction or league-setting data.
- Fail closed for decisions when critical inputs are missing or stale.
- Every recommendation must carry evidence, freshness, confidence and an explanation.
- Record predictions before outcomes are known; preserve historical versions for honest evaluation.
- Market props are supplementary evidence, never primary truth.
- Never claim a test passed, feature deployed, or provider connected unless verified.

## Security baseline still required
Authentication, authorization, secrets management, encryption, rate limiting, audit logging, dependency scanning, backup/restore and production deployment controls are not implemented in this starter.
