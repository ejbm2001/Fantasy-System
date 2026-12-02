# D.N.A. Development Status

Last updated: 2026-12-02

## Repository controls
- Repository: ejbm2001/Fantasy-System (public; privacy decision remains open).
- Default branch: main.
- Active development branch: feature/prediction-proof-ledger (PR #2 targets foundation/phase-0-1).
- Prediction-proof work remains isolated on feature/prediction-proof-ledger and is tracked in draft PR #2.
- No changes have been merged to main and no production deployment is claimed.

## Latest verification
- Earlier baseline CI passed Python 3.11/3.12 tests, Alembic migration, Ruff lint/format and dependency audit.
- Those baseline results predate the prediction-proof branch and do not verify its latest code.
- Full CI passed on commit 8acbb20cea2907e6f254578411d970b257744e77: Python 3.11/3.12 tests, Alembic upgrade, Ruff lint/format and dependency audit.
- Yahoo roster identity resolver and parser tests were then added. On commit 9e6761a, 156 tests passed on both Python versions and migrations passed, but Ruff formatting/lint checks caught issues subsequently corrected.
- Yahoo API roster read route and request tests were added after the parser. On the subsequent PR run, 165 tests passed on Python 3.11 and 3.12, Alembic migrations passed, Ruff lint passed, and dependency audit passed; Ruff formatting failed only on one line in `app/main.py`. That formatting issue was corrected in commit `bd4c612f6ffb91dc014fa350aca77f003ac8e44c`. The corrected commit still requires a fresh full CI run; do not mark the Yahoo API endpoint verified until that run is green.
- CI passing on SQLite does not constitute production database verification.

## Phase status
| Phase | Status | Current evidence / remaining boundary |
|---|---|---|
| 0 — Access and baseline audit | Baseline inspected | Repository, branches, PR and CI inspected; main untouched. |
| 1 — Data Integrity Firewall | Guarded ingestion foundation implemented; not production complete | Evidence records, provenance, category freshness, provider-ID crosswalk, collision rejection, durable conflicts, canonical player master, source registry and migrations. Live NFL provider authenticity, retries/backoff, practice participation and inactive feeds remain. |
| 2 — League Truth Lock | Domain schema, scoped repository and authenticated read endpoint implemented; provider integration not started | League profiles carry owner/provider/user/league/team/season, config JSON/hash, verification state and retrieval timestamp. Yahoo OAuth/import and authoritative config reconciliation remain. |
| 3 — Decision Safety Gate | Initial evidence-category gate implemented | Blocks missing, stale, inferred and conflicting critical evidence. League scoring/eligibility, game lock, inactive status and confidence integration remain. |
| 4 — Continuous Regression Lab | Prior proof stack verified; Yahoo API route awaits fresh green CI | GitHub Actions passed Python 3.11/3.12 tests, Alembic, Ruff and dependency audit on commit 8acbb20. New roster parser tests passed in the first run (156 per Python version), but lint/format corrections require a fresh full green run on current head. |
| 5 — Integration Resilience | Partial | Yahoo league/roster GET clients use a fixed HTTPS host, bounded timeout/retries and redirect refusal. OAuth authorization/callback/refresh and live NFL provider ingestion remain. |
| 6 — Prediction Proof and Calibration | Projection/ranking proof verified in CI; start/sit extension committed, CI pending | Immutable forecasts/outcomes, PPR results adapter, tenant-scoped MAE/RMSE, Spearman and top-K reports. Start/sit paired counterfactual capture, immutable outcomes, authenticated API and PPR scoring integration are committed but awaiting CI. No live feed run, production DB verification, confidence calibration or waiver scoring is complete. |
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

### Start/sit counterfactual proof (implementation committed; latest CI pending)
- Immutable start/sit decisions capture the recommended player, one alternative with both players' lineup eligibility asserted, lineup slot, both projected point values, decision/lock/kickoff timestamps, league scoring format and configuration hash, roster snapshot, evidence snapshot, model version and digest.
- The API verifies the authenticated user's stored league profile is marked verified and that its configuration hash matches the submitted decision. Current Yahoo profile ingestion cannot yet create verified profiles, so live capture remains fail-closed until that integration exists.
- Eligibility flags are preserved as upstream verification assertions with the roster/evidence snapshots; authoritative roster import and server-side eligibility resolution remain an integration gap.
- Both players must have verified final PPR outcomes before the decision is scored. Exact retries are idempotent; changed finalized results are rejected.
- The authenticated POST /v1/decisions/start-sit captures decisions; GET /v1/accuracy/start-sit reports recommendation wins/losses/ties, win rates and actual point differential.
- Weekly finalized-results scoring invokes the paired decision scorer. Non-PPR/custom scoring is excluded until a league-specific scoring calculator exists.
- Tests cover pre-kickoff capture, lock validation, idempotency, missing alternative results, tenant/league isolation and paired point differential. Latest CI verification is pending.

### Waiver decision proof (implementation committed; CI pending)
- Waiver evaluation must preserve the recommended add, suggested drop, roster/league context, claim priority or acquisition result where known, and a pre-decision comparison horizon. It must compare replacement value over the chosen horizon and distinguish temporary from long-term roster value.
- Immutable decision capture stores the proposed add/drop, league configuration hash, waiver priority when known, temporary/permanent intent, selected short-term horizon, model version, roster/evidence snapshots and digest.
- Capture is server-timestamped and rejected after the waiver deadline; API requires a verified league profile and matching configuration hash.
- Acquisition outcomes distinguish acquired, not acquired and unknown. Paired add/drop actual value can be recorded independently at multiple horizons, with source and record provenance.
- Tenant-scoped endpoints: POST /v1/decisions/waiver, POST /v1/decisions/waiver/{decision_id}/outcomes and GET /v1/accuracy/waivers.
- Immutable SQLite/PostgreSQL mutation guards and tests have been added. The latest waiver commit has not yet passed CI; live provider acquisition verification and actual fantasy accuracy history do not exist yet.
- Acquisition success reporting currently derives from the one-week horizon record; callers should record the acquisition status at horizon 1 even when later horizons are also scored.

## Yahoo integration safety contract and current implementation
- First provider target is Yahoo, but no Yahoo account is connected and no OAuth flow has been run.
- Authorization must use the official OAuth authorization-code flow with server-generated, single-use, short-lived state; PKCE where supported; exact registered redirect URI matching; and CSRF protection.
- Request only minimum read scopes for initial league/team/roster/settings import. No lineup or transaction write scopes initially.
- Authorization codes and tokens must never be logged, committed, returned to the browser, or stored in plaintext.
- OAuth callback must bind provider identity to the already-authenticated D.N.A. user; never accept a caller-supplied owner ID.
- A Yahoo roster payload parser resolves player IDs only through exact `provider=yahoo` crosswalk entries and requires an existing canonical NFL player. It rejects unknown IDs and position conflicts; player names are display-only and never used for identity matching.
- A tenant-scoped `GET /v1/leagues/yahoo/{league_id}/roster` endpoint now loads the authenticated user's encrypted Yahoo token and fetches the stored team roster through the fixed-host read-only client. Unknown crosswalks fail closed; eligible positions remain `provider_observed_unverified`.
- The API route has fixture tests for tenant isolation, auth, token absence, team-key construction and canonical mapping. The first full CI attempt ran 165 tests successfully on both Python versions and passed migrations, lint and dependency audit, but failed formatting; the one-line formatting fix is in commit `bd4c612`. A fresh full CI run is still required.
- Still required: Yahoo authorization URL/callback, code exchange, refresh-token rotation, independent Yahoo user identity confirmation, immutable roster snapshot persistence, server-side eligibility verification, and a registered Yahoo app with configured client credentials/redirect URI.
- Import Return of the Masters (Yahoo league 131831) only after explicit Yahoo consent. House of Pain (1308208) must remain a separate tenant-scoped league profile.
- The parser is implemented but not yet a live Yahoo integration.

## Next build order
1. Obtain a green CI run for the exact latest Yahoo roster parser branch head and fix all failures.
2. Verify migrations and database immutability on the selected production database, including PostgreSQL.
3. Complete ranking proof capture from the actual ranking publication pipeline, including stable cohort and scoring-format metadata.
4. Complete authoritative eligibility verification and Yahoo truth ingestion for start/sit and waiver capture.
5. Connect waiver acquisition and player-result providers; verify the horizon reports against independently sourced results.
6. Add confidence calibration and champion/challenger evaluation only after enough verified observations exist.
7. Complete live NFL data ingestion, Yahoo OAuth/league import, Decision Safety Gate coverage and operational resilience.
8. Complete security review, controlled release and monitoring.

A committed test is not a passing test. A passing CI run is not a production deployment. A schema migration file is not proof of production database execution. A ranking report is not meaningful until ranking snapshots are actually captured before kickoff and results are independently verified.
