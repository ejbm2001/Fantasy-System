# D.N.A. Development Status

Last updated: 2026-12-07

## Repository controls
- Repository: ejbm2001/Fantasy-System (public; privacy decision remains open).
- Default branch: main.
- Active acceptance branch: `acceptance/phase-0-audit-2026-12-07` (draft PR #6, unmerged).
- PRs #1, #2, #5 and #6 remain open and unmerged; `main` remains untouched.
- No production deployment is claimed.

## Latest verification
- Latest acceptance CI passed on exact branch head `341fb64ec21bde9e99b6966a0cd41411b6fcb1d4` (GitHub Actions run 47866478758).
- Python 3.11 and 3.12: 185 tests passed and one PostgreSQL-only test was skipped in each standard matrix job; Alembic, Ruff lint and formatting passed.
- Dependency audit passed; 81 files passed Ruff formatting.
- Dedicated PostgreSQL 16 CI job migrated through revision 0008 and passed a test confirming all six immutable prediction/start-sit/waiver proof-table triggers reject UPDATE and DELETE.
- This verifies disposable CI PostgreSQL behavior, not production hosting, load/concurrency, backup/restore or operational controls. Live provider feeds remain unverified.
- A start/sit comparison calculation service is now implemented and tested; its probability estimate is explicitly uncalibrated and is not team win probability.

## Phase status
| Phase | Status | Current evidence / remaining boundary |
|---|---|---|
| 0 — Access and baseline audit | Baseline inspected | Repository, branches, PR and CI inspected; main untouched. |
| 1 — Data Integrity Firewall | Guarded ingestion foundation implemented; not production complete | Evidence records, provenance, category freshness, provider-ID crosswalk, collision rejection, durable conflicts, canonical player master, source registry and migrations. Live NFL provider authenticity, retries/backoff, practice participation and inactive feeds remain. |
| 2 — League Truth Lock | Domain schema, scoped repository and authenticated read endpoint implemented; provider integration not started | League profiles carry owner/provider/user/league/team/season, config JSON/hash, verification state and retrieval timestamp. Yahoo OAuth/import and authoritative config reconciliation remain. |
| 3 — Decision Safety Gate | Partial | Evidence-category gate blocks missing, stale, inferred and conflicting critical evidence. The start/sit calculator requires a passed gate, but the API must derive gate results and eligibility from trusted server-side evidence. |
| 4 — Continuous Regression Lab | PASS for current acceptance head | GitHub Actions run 47866478758 passed 185 tests on Python 3.11 and 3.12, Alembic, Ruff lint/format, dependency audit, and a separate PostgreSQL 16 migration/immutability test on exact head 341fb64. |
| 5 — Integration Resilience | Partial | Yahoo league/roster GET clients use a fixed HTTPS host, bounded timeout/retries and redirect refusal. OAuth authorization/callback/refresh and live NFL provider ingestion remain. |
| 6 — Prediction Proof and Calibration | Partial; current proof stack passes CI | Immutable forecasts/outcomes, PPR results adapter, tenant-scoped MAE/RMSE, Spearman and top-K reports, paired start/sit counterfactual capture/scoring, and waiver add/drop outcomes exist. New comparison calculation returns expected edge, uncertainty bounds and an uncalibrated player-vs-player probability. Live feed capture, production database operations, adequate samples and calibration remain; disposable PostgreSQL migrations and immutable proof triggers now pass CI. |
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
- The API verifies the authenticated user's stored league profile is marked verified and that its configuration hash matches the submitted decision. Current Yahoo profile ingestion cannot yet create verified profiles, so live capture remains fail-closed until that integration exists.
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
- First provider target is Yahoo, but no Yahoo account is connected and no OAuth flow has been run.
- Authorization must use the official OAuth authorization-code flow with server-generated, single-use, short-lived state; PKCE where supported; exact registered redirect URI matching; and CSRF protection.
- Request only minimum read scopes for initial league/team/roster/settings import. No lineup or transaction write scopes initially.
- Authorization codes and tokens must never be logged, committed, returned to the browser, or stored in plaintext.
- OAuth callback must bind provider identity to the already-authenticated D.N.A. user; never accept a caller-supplied owner ID.
- A Yahoo roster payload parser resolves player IDs only through exact `provider=yahoo` crosswalk entries and requires an existing canonical NFL player. It rejects unknown IDs and position conflicts; player names are display-only and never used for identity matching.
- A tenant-scoped `GET /v1/leagues/yahoo/{league_id}/roster` endpoint now loads the authenticated user's encrypted Yahoo token and fetches the stored team roster through the fixed-host read-only client. Unknown crosswalks fail closed; eligible positions remain `provider_observed_unverified`.
- The API route has fixture tests for tenant isolation, auth, token absence, team-key construction and canonical mapping. The current acceptance CI passes on the latest branch head; live OAuth authorization and provider identity binding are still not implemented.
- Still required: Yahoo authorization URL/callback, code exchange, refresh-token rotation, independent Yahoo user identity confirmation, immutable roster snapshot persistence, server-side eligibility verification, and a registered Yahoo app with configured client credentials/redirect URI.
- Import Return of the Masters (Yahoo league 131831) only after explicit Yahoo consent. House of Pain (1308208) must remain a separate tenant-scoped league profile.
- The parser is implemented but not yet a live Yahoo integration.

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
