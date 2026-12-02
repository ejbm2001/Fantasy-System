# D.N.A. Acceptance Status — 2026-12-02

## Repository and release boundary

- Repository: `ejbm2001/Fantasy-System`
- Default branch: `main`
- Foundation branch: `foundation/phase-0-1`
- Prediction proof branch: `feature/prediction-proof-ledger`
- Pull request #1 (foundation) and pull request #2 (prediction proof) remain open and unmerged.
- No deployment has been performed.
- Do not merge or deploy until the exact latest feature head has green CI and required security review.

## Verified CI evidence

Foundation commit `563611ce621e71fab0746899cefa714fece6d737` has successful GitHub Actions run `46716945833`.

Verified job results:
- Python 3.12 test-and-lint: success; pytest reported 98 passed.
- Python 3.11 test-and-lint: success.
- Alembic upgrade/current: success in both Python matrix jobs.
- Ruff lint and formatting: success in both Python matrix jobs.
- Dependency audit: success.

This evidence applies to the foundation commit above. It does not verify the prediction-proof feature branch or any later commits.

## Prediction proof branch changes

Feature branch latest commit at the time of this report:
`3e86ca21b6a256caa0ebe1fe3b198335d5575d89`

Implemented:
- Immutable pre-kickoff forecast snapshots with SHA-256 evidence digest.
- Separate, source-attributed immutable outcomes.
- SQLite and PostgreSQL database-level update/delete protection.
- nflverse weekly PPR results adapter with schema and provenance validation.
- Canonical player crosswalk requirement; unknown provider IDs are skipped.
- Explicit final-stat confirmation before scoring.
- PPR-only scoring; custom scoring remains excluded pending league-specific calculators.
- Tenant-scoped MAE/RMSE projection report service and authenticated read endpoint.
- Separate regular-season and postseason forecast scopes.

## Defects found and corrected during review

1. Tenant isolation in results scoring:
   - The initial scorer selected matching forecasts without filtering by tenant owner.
   - The scorer now requires an explicit `owner_id` and filters forecast rows to that owner.
   - Added regression coverage proving tenant B's forecast receives no outcome when tenant A's scoring job runs.

2. Retry safety:
   - Re-running a completed scoring job could previously raise on an already-scored immutable prediction.
   - The scorer now skips forecasts that already have an outcome.
   - Added regression coverage proving the retry produces zero additional outcomes.

3. Alembic migration graph:
   - The feature initially introduced a second migration revision with the same parent as the OAuth token-vault migration, creating multiple migration heads.
   - Prediction proof migration is now revision `0006_prediction_proof`, chained after `0005_oauth_token_vault`.
   - The duplicate `0005_prediction_proof` migration file was removed.

## Verification still required

- GitHub Actions has not produced a run for the latest feature-branch head. The tenant-isolation/retry tests and corrected migration chain are committed but not yet executed in CI.
- A local clone/test attempt was blocked because the execution environment could not resolve github.com.
- Live nflverse ingestion has not been exercised.
- Production PostgreSQL migration and trigger behavior have not been verified.
- Accuracy currently covers projection MAE/RMSE only. Ranking correlation, start/sit outcomes, waiver outcomes, calibration, champion/challenger model comparison, scheduled collection and accuracy UI remain unimplemented.
- No live Yahoo OAuth consent, token exchange or league import has been completed.
- Independent penetration testing, full tenant isolation review, production key management and operational monitoring remain outstanding.

## Next acceptance sequence

1. Obtain green CI on the exact latest feature branch head: Python 3.11/3.12 tests, Alembic upgrade/current, Ruff lint/format and pip-audit.
2. Verify the corrected tenant isolation, retry behavior, and complete migration upgrade/downgrade on CI.
3. Add a real database-backed concurrent scoring/idempotency test and verify PostgreSQL triggers.
4. Add source authenticity, feed freshness, scheduled collection and durable raw payload provenance.
5. Complete Yahoo OAuth and tenant-bound league import only after credentials and callback controls are configured.
6. Expand prediction proof to ranking, start/sit, waiver and calibration metrics.
7. Continue security acceptance tests, integration resilience, controlled release and monitoring.

A committed test is not a passing test. A passing CI run is not a production deployment. A migration file is not proof of a production database upgrade.
