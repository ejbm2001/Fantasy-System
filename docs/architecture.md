# D.N.A. Architecture Baseline

## Product objective
D.N.A. is a fantasy football decision-support system that optimizes league-specific decisions using verified evidence, not generic projected points alone.

## Technical direction
- API: Python 3.11+ and FastAPI.
- Validation: Pydantic.
- Persistence: SQLAlchemy 2.x with Alembic migrations.
- Tests: pytest and FastAPI TestClient.
- Quality: Ruff, Python 3.11/3.12 CI and pip-audit.
- SQLite is a local development and CI database only; production database selection remains open.

## Service boundaries
1. Ingestion adapters — provider-specific collection and normalization.
2. Canonical football data — players, teams, games, transactions, injuries, usage and statistics.
3. League truth — isolated league configuration, roster, scoring and transaction state.
4. Evidence and integrity — provenance, freshness, confidence, conflicts and validation.
5. Decision engine — projections, matchup analysis, roster optimization and win probability.
6. Proof engine — immutable prediction records, outcomes, calibration and regression analysis.
7. API and user experience — authenticated access and explainable recommendations.

## Implemented persistence baseline
- Evidence records preserve entity, category, claim, provider record, verification state, retrieval time and optional payload digest.
- Provider player-ID crosswalk rejects remapping an existing provider ID to another canonical ID.
- Conflict records persist competing values and providers; they do not select a winner.
- Source registry records supported evidence categories and is disabled by default until explicitly reviewed.
- Canonical NFL player master records require source provider, source record ID and retrieval timestamp; older snapshots cannot overwrite newer ones.
- League profiles are keyed by owner, provider, provider league and season. Repository reads always include owner scope; configuration hashes are deterministic.

## Authentication boundary\nThe API now has a protected identity endpoint that accepts signed HS256 JWTs and validates signature, issuer, audience, expiry and subject. The owner identifier is derived only from the verified subject claim; no request-supplied owner ID is accepted by this endpoint. Protected routes fail closed when the JWT secret is absent or shorter than 32 characters. This is an authentication integration boundary, not a complete account system: token issuance, refresh/revocation, key rotation, MFA, rate limiting, audit logging, secret-manager integration and production authorization policy remain outstanding. Use a trusted identity provider to issue tokens; do not expose the signing secret to clients.\n\n## League tenant isolation boundary
The current league repository requires an explicit owner_id for every read and write and includes that owner in all lookup predicates and uniqueness keys. This is a domain-level isolation primitive, not a complete security boundary: authenticated identity binding, authorization middleware, database row-level security and adversarial isolation testing are still required before production or real OAuth tokens.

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

## Not implemented / external prerequisites
No live NFL source adapter, Yahoo/ESPN/Sleeper OAuth connection, provider credential storage, imported league data, or authoritative player feed is active. Source registry entries are not evidence of source access or source authority. Authentication, authorization, secrets management, encryption, rate limiting, audit logging, backup/restore and production deployment controls remain required before handling real user data.
