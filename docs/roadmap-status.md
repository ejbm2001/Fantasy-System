# D.N.A. Development Status

Last updated: 2026-12-18

## Current integration snapshot — supersedes the historical 2026-12-07 snapshot below

- **Yahoo policy:** The current Yahoo Fantasy API access application states the API is read-only. Any product surface displaying Yahoo-sourced data must implement Yahoo's attribution requirement (“Fantasy data provided by Yahoo Fantasy”), official logo treatment, and link to Yahoo Fantasy before release. OAuth consent is not proof of API entitlement. References: https://sports.yahoo.com/developer/access/ and https://sports.yahoo.com/developer/.

- Active integration: [draft PR #9](https://github.com/ejbm2001/Fantasy-System/pull/9), branch `integration/phase0-intelligence-reconciliation-2026-12-17`, latest exact-head verification `4f2defe43cf07d919cd3014d4887d0363c4adea2`. PR remains open, draft, and unmerged. No deployment has occurred.
- Exact-head CI: push [run 50218622319](https://github.com/ejbm2001/Fantasy-System/actions/runs/50218622319) and PR [run 50218627865](https://github.com/ejbm2001/Fantasy-System/actions/runs/50218627865), both on `4f2defe43cf07d919cd3014d4887d0363c4adea2`; all four jobs passed in both runs (Python 3.11, Python 3.12, dependency audit, PostgreSQL immutability/backup). Each Python version reported **760 passed, 8 skipped, 5 warnings, 15 subtests**; the new CI step also started Uvicorn and successfully verified live HTTP health and OpenAPI responses on both Python versions. Ruff lint/format passed. Dependency audit found no known vulnerabilities. PostgreSQL 16 migrations, immutable proof triggers, and backup/restore parity passed.
- **Implemented and CI-tested, not live-verified:** tenant-scoped numeric prediction ledger and calibration diagnostics; immutable binary probability forecast/outcome tables; owner-scoped probability outcome recording service; authenticated event-specific Brier/log-loss/reliability reporting with model-version metrics and source/finality provenance; start/sit event-probability capture; Yahoo OAuth/token-vault/disconnect safeguards; league/roster isolation; source-derived kickoff safeguards; 18 football-intelligence modules.
- **Probability boundary:** start/sit event probability (“recommended player outscores eligible alternative”) is captured from the existing bounded two-point projection uncertainty scenarios. Those probabilities are explicitly uncalibrated; they are now measurable, not proven reliable. The existing route does not supply complete lineup-level team outcome scenarios, so matchup win probability is not yet produced. The binary outcome service is not yet connected to an authoritative final-results/stat-correction workflow; unresolved forecasts remain unscored.
- **Decision-engine integration gap:** usage, opponent-defense and availability evidence is validated for identity, provenance and freshness, but these metrics do not adjust projection means or scenario probabilities. No arbitrary weights are invented.
- **Yahoo live integration blocked:** Yahoo app entitlement/approval and real consent are not complete; authenticated import can promote complete OAuth-bound profiles but has not been exercised against a real Yahoo account. No real Yahoo league has been verified. No live NFL projection/schedule source is confirmed active.
- **Acceptance remaining:** the automated CI API startup/health/OpenAPI smoke has passed, but the separate manual disposable-database/API smoke, two-user runtime isolation checks, full synthetic end-to-end decision/waiver tests, and final-results reconciliation remain outstanding. Real Yahoo refresh/disconnect also remains blocked by external Yahoo approval and OAuth authorization.
- **Release boundary:** no merge, deploy, production data use, lineup/waiver/trade write, or claim of calibrated real-world superiority.

The dated 2026-12-07 phase table and notes below are retained as historical audit context; use this current snapshot and [Weekend Test Readiness](WEEKEND_LIVE_TEST_READINESS.md) for present status.


## Repository controls
- Repository: ejbm2001/Fantasy-System (public; privacy decision remains open).
- Default branch: main.
- Active acceptance branch: `acceptance/phase-0-audit-2026-12-07` (draft PR #6, unmerged).
- PRs #1, #2, #5 and #6 remain open and unmerged; `main` remains untouched.
- No production deployment is claimed.

## Latest verification

- Exact active acceptance branch head verified: commit `4ee856144412cb8a9d05794de3c7697ac8ad01ee`.
- GitHub Actions run [47967173500](https://github.com/ejbm2001/Fantasy-System/actions/runs/47967173500) completed successfully on that exact head. Python 3.11 and 3.12 each report **381 passed, 8 skipped**; Ruff lint and formatting passed; dependency audit reported no known vulnerabilities.
- The dedicated PostgreSQL 16 job passed 8 tests. It applied migrations through `0010_league_roster_eligibility`, verified immutable proof triggers, and verified backup/restore parity for Alembic version, six proof-table row counts and six immutable triggers.
- The eight skipped tests are environment-gated; the PostgreSQL-specific checks are executed in their own CI job. The run is CI evidence for this acceptance branch only.
- Latest CI does not prove live Yahoo authorization/import, live NFL/weather/injury ingestion, calibrated accuracy, production security, production operations or deployment.
- Synthetic fixtures and test scenarios are not current NFL data and must never be used as live recommendations.

See [the local pre-Yahoo test runbook](pre-yahoo-test-runbook.md) for safe offline test instructions and the [pre-Yahoo test readiness plan](pre-yahoo-test-readiness.md) for remaining acceptance gates.

## Phase status
| Phase | Status | Current evidence / remaining boundary |
|---|---|---|
| 0 — Access and baseline audit | Baseline inspected | Repository, branches, PR and CI inspected; main untouched. |
| 1 — Data Integrity Firewall | Guarded ingestion foundation implemented; not production complete | Evidence records, provenance, category freshness, provider-ID crosswalk, collision rejection, durable conflicts, canonical player master, source registry and migrations. Live NFL provider authenticity, retries/backoff, practice participation and inactive feeds remain. |
| 2 — League Truth Lock | Import/OAuth implementation present; live verification blocked | League profiles carry owner/provider/user/league/team/season, config JSON/hash, verification state and retrieval timestamp. Yahoo authorization-code flow, one-time state, PKCE, OIDC ID-token validation, encrypted token vault, refresh rotation, league/team discovery and authenticated league import have fixture coverage. No real Yahoo authorization/import has occurred; imported profiles remain partial until authoritative settings are reconciled. |
| 3 — Decision Safety Gate | Partial | Evidence-category gate blocks missing, stale, inferred and conflicting critical evidence. The start/sit calculator requires a passed gate, but the API must derive gate results and eligibility from trusted server-side evidence. |
| 4 — Continuous Regression Lab | Prior baseline PASS; latest endpoint changes need rerun | Run 47866478758 passed 185 tests on Python 3.11/3.12 plus migrations, Ruff, dependency audit and PostgreSQL 16 immutability. Run 47872598939 passed tests/migrations, PostgreSQL and audit but failed Ruff; correction run 47872822884 was cancelled. Do not mark the current branch head green until a complete rerun passes. |
| 5 — Integration Resilience | Partial | Yahoo league/roster GET clients use a fixed HTTPS host, bounded timeout/retries and redirect refusal. OAuth authorization/callback, PKCE/OIDC validation, encrypted token storage/refresh rotation and authenticated league discovery/import are implemented with fixtures; live Yahoo authorization and live NFL provider ingestion remain unverified. |
| 6 — Prediction Proof and Calibration | Partial; explicit binary probability ledger implemented and CI-verified | Numeric projection ledger plus immutable binary probability forecast/outcome tables, tenant-scoped event-specific Brier/log-loss/reliability reporting, and automatic start/sit outscore-probability capture. Start/sit probabilities remain uncalibrated; matchup win probability is not generated because full lineup-level team scenarios are not supplied. Outcome ingestion still needs authoritative finality/stat-correction integration; adequate real samples and temporal calibration remain outstanding. PostgreSQL migrations, immutability and backup/restore pass CI. |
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

### Ranking accuracy (implementation and CI verified; capture pipeline pending)
- Ranking forecasts must be stored as prediction_type="ranking", with predicted_value representing published rank (1 is best). They are not inferred from projection records.
- The report compares ranks to actual fantasy points using Spearman rank correlation and top-K hit rate.
- Cohorts are separated by week, position, scoring format and league, preventing comparisons across unlike ranking sets.
- Tenant ownership is derived from the authenticated user; the API does not accept owner_id from callers.
- Empty and statistically undefined samples return null metrics rather than fabricated accuracy.
- Authenticated endpoint: GET /v1/accuracy/rankings.
- Tests for perfect rank ordering, top-five hits, tenant isolation and empty samples pass in the current GitHub Actions suite.

### Start/sit counterfactual proof (implementation and CI verified; live integration pending)
- Immutable start/sit decisions capture the recommended player, one alternative with both players' lineup eligibility asserted, lineup slot, both projected point values, decision/lock/kickoff timestamps, league scoring format and configuration hash, roster snapshot, evidence snapshot, model version and digest.
- The API verifies the authenticated user's stored league profile is marked verified and that its configuration hash matches the submitted decision. Authenticated Yahoo import can create a verified profile only after full settings and owned-team validation; real-provider verification remains outstanding.
- Eligibility flags are preserved as upstream verification assertions with the roster/evidence snapshots; authoritative roster import and server-side eligibility resolution remain an integration gap.
- Both players must have verified final PPR outcomes before the decision is scored. Exact retries are idempotent; changed finalized results are rejected.
- The authenticated POST /v1/decisions/start-sit captures decisions; GET /v1/accuracy/start-sit reports recommendation wins/losses/ties, win rates and actual point differential.
- Weekly finalized-results scoring invokes the paired decision scorer. Non-PPR/custom scoring is excluded until a league-specific scoring calculator exists.
- Tests cover pre-kickoff capture, lock validation, idempotency, missing alternative results, tenant/league isolation and paired point differential. The current acceptance CI passed 185 tests on Python 3.11 and 3.12.

### Start/sit decision calculation (implemented; integration and calibration pending)
- The pure calculation service compares two same-format sourced projections after verified league truth, verified eligibility and a passed evidence gate are asserted.
- It reports expected point differential, P10/P90 uncertainty bounds, decision value in points and a normal-approximation probability that the recommended candidate outscores the alternative.
- The probability is explicitly marked uncalibrated and is not team win probability. Correlation is an explicit modeling assumption.
- It rejects stale/future projections, stale/future league truth, post-lock calculations and failed prerequisites.
- It is not yet wired to a server-derived evidence/eligibility pipeline or actual live projection sources. Do not expose caller-controlled gate/eligibility booleans as trusted authorization.

### Waiver decision proof (implementation and CI verified; live provider scoring pending)
- Waiver evaluation must preserve the recommended add, suggested drop, roster/league context, claim priority or acquisition result where known, and a pre-decision comparison horizon. It must compare replacement value over the chosen horizon and distinguish temporary from long-term roster value.
- Immutable decision capture stores the proposed add/drop, league configuration hash, waiver priority when known, temporary/permanent intent, selected short-term horizon, model version, roster/evidence snapshots and digest.
- Capture is server-timestamped and rejected after the waiver deadline; API requires a verified league profile and matching configuration hash.
- Acquisition outcomes distinguish acquired, not acquired and unknown. Paired add/drop actual value can be recorded independently at multiple horizons, with source and record provenance.
- Tenant-scoped endpoints: POST /v1/decisions/waiver, POST /v1/decisions/waiver/{decision_id}/outcomes and GET /v1/accuracy/waivers.
- Immutable SQLite/PostgreSQL mutation guards and tests pass CI, including the PostgreSQL 16 trigger test. Live provider acquisition verification and actual fantasy accuracy history do not exist yet.
- Acquisition success reporting currently derives from the one-week horizon record; callers should record the acquisition status at horizon 1 even when later horizons are also scored.

## Yahoo integration safety contract and current implementation
- First provider target is Yahoo. No Yahoo account is connected and no live OAuth flow has been run.
- The server-side authorization-code flow, server-generated single-use state, PKCE S256, exact HTTPS redirect URI binding, and CSRF/replay protection are implemented and covered by mocked/fixture tests.
- Request only minimum read scopes for initial league/team/roster/settings import. No lineup or transaction write scopes initially.
- Authorization codes and tokens must never be logged, committed, returned to the browser, or stored in plaintext.
- OAuth callback validates Yahoo's signed OIDC ID token (issuer, audience, signature, expiry and nonce) and stores provider identity against the tenant bound to the consumed state; ordinary API identity is derived from the authenticated D.N.A. user, never a caller-supplied owner ID.
- A Yahoo roster payload parser resolves player IDs only through exact `provider=yahoo` crosswalk entries and requires an existing canonical NFL player. It rejects unknown IDs and position conflicts; player names are display-only and never used for identity matching.
- A tenant-scoped `GET /v1/leagues/yahoo/{league_id}/roster` endpoint now loads the authenticated user's encrypted Yahoo token and fetches the stored team roster through the fixed-host read-only client. Unknown crosswalks fail closed; eligible positions remain `provider_observed_unverified`.
- The API route has fixture tests for tenant isolation, auth, token absence, exact game/league/team identity binding, profile freshness, token-vault failure handling, and canonical mapping. The authenticated roster path persists snapshots; live OAuth authorization and provider identity have not yet been verified against a real Yahoo account.
- Implemented with fixture tests: authorization URL/callback, authorization-code exchange, PKCE verifier, OIDC identity validation, encrypted token storage, refresh-token rotation, logged-in-user league/team discovery, authenticated league import, exact-ID roster parsing, verified roster snapshot persistence, and server-side lineup eligibility checks. Still required: registered/approved Yahoo app with configured credentials/redirect URI, real user consent, live identity/import/roster verification, and manual reconciliation of both leagues' authoritative settings.
- Import Return of the Masters (Yahoo league 131831) only after explicit Yahoo consent. House of Pain (1308208) must remain a separate tenant-scoped league profile.
- The parser/import endpoints are implemented but remain unverified against a real Yahoo account. Imported league profiles deliberately remain `partial` until required truth fields are reconciled.

## Next build order
1. Expand adversarial tenant-isolation tests and PostgreSQL concurrency, rollback/recovery and backup/restore acceptance.
2. Complete Yahoo OAuth authorization-code flow, verified Yahoo identity binding, refresh rotation and read-only league/settings/roster import.
3. Complete ranking proof capture from the actual ranking publication pipeline, including stable cohort and scoring-format metadata.
4. Complete authoritative eligibility verification and connect server-derived evidence gates to start/sit and waiver decisions.
5. Connect live NFL usage, matchup, injury, transaction, weather and waiver data sources with source licensing and freshness controls.
6. Connect waiver acquisition and player-result providers; verify horizon reports against independently sourced results.
7. Add confidence calibration and champion/challenger evaluation only after enough verified observations exist.
8. Complete security review, controlled release and monitoring.

A committed test is not a passing test. A passing CI run is not a production deployment. A schema migration file is not proof of production database execution. A ranking report is not meaningful until ranking snapshots are actually captured before kickoff and results are independently verified.


## 2026-12-07 pre-Yahoo test readiness

The detailed offline acceptance checklist is maintained in [pre-yahoo-test-readiness.md](pre-yahoo-test-readiness.md). It separates tests that can be completed with synthetic fixtures from the small set that genuinely require Yahoo approval.

Critical current correction: the fully green baseline at commit `341fb64` does not include the latest Yahoo discovery/import endpoint changes. Run `47872598939` passed tests and migrations but failed Ruff; the formatting correction's run `47872822884` was cancelled. A fresh complete CI run is required before the latest branch is called green.

No Yahoo live authorization, real NFL provider activation, production database, production deployment, merge, or production-data operation is claimed.
