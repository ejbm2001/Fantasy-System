# D.N.A. — Decision Network Advantage

## Foundation scaffold (Phase 0 / early Phase 1)

This repository contains the initial, deliberately limited backend scaffold. It is **not a deployed service**, a live fantasy optimizer, or a completed D.N.A. phase.

### Included
- FastAPI health and database-readiness endpoints
- Environment-based application settings
- SQLAlchemy persistence foundation
- Season-scoped league identity and league-scoped scoring-rule uniqueness
- League-level source and retrieval-time fields
- Explicit verified / inferred / unknown / conflicted truth states
- Conservative recommendation safety gate
- Local unit tests and GitHub Actions CI

### Verified locally for this commit
- 9 pytest tests pass.
- No live provider adapter, real optimizer, durable production database, prediction ledger, calibration engine, or deployment is included.

### Safety boundaries
- Never commit provider credentials, passwords, or production secrets.
- Unknown or conflicting league truth must not be treated as verified.
- Provider-specific scoring semantics require separate contract and parity tests.
- A local test pass is not evidence of live Yahoo integration or production readiness.

### Next foundation work
1. Add field-level provenance, freshness policies, and last-known-good quarantine.
2. Add versioned database migrations and persistence/restart tests.
3. Implement isolated Yahoo/ESPN/Sleeper adapters and contract tests.
4. Persist canonical league profiles separately by provider, league, and season.
5. Integrate hard constraints into a real optimizer and execute regression cases.
6. Add prediction/outcome ledger and leakage-safe calibration only after data gates pass.
