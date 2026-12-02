# D.N.A. Development Status

Last updated: 2026-12-02

## Repository controls
- Repository: ejbm2001/Fantasy-System (public; privacy decision remains open).
- Default branch: main.
- Active development branch: foundation/phase-0-1.
- Prediction-proof work remains isolated on feature/prediction-proof-ledger and is tracked in draft PR #2.
- No changes have been merged to main and no production deployment is claimed.

## Latest verification
- Earlier baseline CI passed Python 3.11/3.12 tests, Alembic migration, Ruff lint/format and dependency audit.
- Those baseline results predate the prediction-proof branch and do not verify its latest code.
- The latest prediction-proof branch commits have not yet returned a GitHub Actions run/status in the repository API. Treat all new tests and migrations as unverified until the workflow reports green on the exact branch head.
- CI passing on SQLite does not constitute production database verification.

## Phase status
| Phase | Status | Current evidence / remaining boundary |
|---|---|---|
| 0 — Access and baseline audit | Baseline inspected | Repository, branches, PR and CI inspected; main untouched. |
| 1 — Data Integrity Firewall | Guarded ingestion foundation implemented; not production complete | Evidence records, provenance, category freshness, provider-ID crosswalk, collision rejection, durable conflicts, canonical player master, source registry and migrations. Live NFL provider authenticity, retries/backoff, practice participation and inactive feeds remain. |
| 2 — League Truth Lock | Domain schema, scoped repository and authenticated read endpoint implemented; provider integration not started | League profiles carry owner/provider/user/league/team/season, config JSON/hash, verification state and retrieval timestamp. Yahoo OAuth/import and authoritative config reconciliation remain. |
| 3 — Decision Safety Gate | Initial evidence-category gate implemented | Blocks missing, stale, inferred and conflicting critical evidence. League scoring/eligibility, game lock, inactive status and confidence integration remain. |
| 4 — Continuous Regression Lab | CI configured; feature branch verification pending | Python 3.11/3.12 tests, migration upgrade/current, Ruff lint/format and dependency audit are configured. Latest prediction-proof head has no verified workflow result yet. |
| 5 — Integration Resilience | Not started | No live provider API clients, retries, backoff, circuit breaker or outage recovery. |
| 6 — Prediction Proof and Calibration | Initial ledger, results adapter, projection reports and ranking reports committed; CI verification pending | Immutable pre-kickoff forecast snapshots and separate outcomes; SQLite/PostgreSQL mutation-blocking triggers; source-attributed scoring; PPR-only nflverse scoring; tenant-scoped projection MAE/RMSE; tenant-scoped ranking Spearman correlation and top-K hit rate. No live feed run, production DB verification, calibration, start/sit scoring or waiver scoring is complete. |
| 7 — Autonomous Remediation | Not started | Not implemented. |
| 8 — Controlled Release and Monitoring | Not started | No production hosting, monitoring or release pipeline. |

## Accuracy proof expansion

### Projection accuracy
- Separate forecast and outcome tables retain pre-kickoff prediction snapshots and source-attributed actuals.
- Projection reports calculate count, MAE and RMSE from persisted outcomes.
- Reports are tenant-scoped and exposed through authenticated GET /v1/accuracy/projections.
- nflverse PPR scoring is restricted to forecasts explicitly marked PPR; custom scoring is excluded until a league-specific scoring calculator exists.
- Results scoring requires canonical player crosswalk resolution and explicit final-stat confirmation. Changed results/source identities after immutable scoring are rejected; exact retries are idempotent.
- CI and live feed execution remain unverified.

### Ranking accuracy (new; implementation committed, CI pending)
- Ranking forecasts must be stored as prediction_type="ranking", with predicted_value representing published rank (1 is best). They are not inferred from projection records.
- The report compares ranks to actual fantasy points using Spearman rank correlation and top-K hit rate.
- Cohorts are separated by week, position, scoring format and league, preventing comparisons across unlike ranking sets.
- Tenant ownership is derived from the authenticated user; the API does not accept owner_id from callers.
- Empty and statistically undefined samples return null metrics rather than fabricated accuracy.
- Authenticated endpoint: GET /v1/accuracy/rankings.
- Tests added for perfect rank ordering, top-five hits, tenant isolation and empty samples. These tests have not yet run in GitHub Actions.

### Start/sit and waiver decision proof (not implemented)
- Start/sit evaluation must preserve the recommended starter, eligible alternative, decision timestamp, league scoring/roster context, expected points and both players' final outcomes. It must measure whether the recommendation beat the available alternative, not simply whether the starter scored well.
- Waiver evaluation must preserve the recommended add, suggested drop, roster/league context, claim priority or acquisition result where known, and a pre-decision comparison horizon. It must compare replacement value over the chosen horizon and distinguish temporary from long-term roster value.
- No start/sit or waiver success rate may be reported until these counterfactual inputs and outcomes are captured.

## Yahoo integration safety contract (design only)
- First provider target is Yahoo, but no Yahoo account is connected and no OAuth flow has been run.
- Authorization must use the official OAuth authorization-code flow with server-generated, single-use, short-lived state; PKCE where supported; exact registered redirect URI matching; and CSRF protection.
- Request only minimum read scopes for initial league/team/roster/settings import. No lineup or transaction write scopes initially.
- Authorization codes and tokens must never be logged, committed, returned to the browser, or stored in plaintext.
- OAuth callback must bind provider identity to the already-authenticated D.N.A. user; never accept a caller-supplied owner ID.
- Import must preserve raw provider identifiers and retrieval timestamps, normalize into a versioned league configuration contract, mark each field verified/inferred/unknown, and retain conflicts.
- Import Return of the Masters (Yahoo league 131831) only after explicit Yahoo consent. House of Pain (1308208) must remain a separate tenant-scoped league profile.
- This section is an implementation contract, not evidence that live OAuth or Yahoo import exists.

## Next build order
1. Obtain a green CI run for the exact latest feature branch head and fix all failures.
2. Verify migrations and database immutability on the selected production database, including PostgreSQL.
3. Complete ranking proof capture from the actual ranking publication pipeline, including stable cohort and scoring-format metadata.
4. Implement start/sit counterfactual capture and outcome evaluation.
5. Implement waiver add/drop counterfactual capture and horizon-based outcome evaluation.
6. Add confidence calibration and champion/challenger evaluation only after enough verified observations exist.
7. Complete live NFL data ingestion, Yahoo OAuth/league import, Decision Safety Gate coverage and operational resilience.
8. Complete security review, controlled release and monitoring.

A committed test is not a passing test. A passing CI run is not a production deployment. A schema migration file is not proof of production database execution. A ranking report is not meaningful until ranking snapshots are actually captured before kickoff and results are independently verified.
