# D.N.A. Development Status

Last updated: 2026-12-02

## Repository controls
- Repository: ejbm2001/Fantasy-System (public; privacy decision remains open).
- Default branch: main.
- Active development branch: foundation/phase-0-1.
- Pull request #1 remains open and unmerged.
- No changes have been merged to main and no production deployment is claimed.

## Latest verification
- Earlier baseline run 46694452589 passed Python 3.11/3.12 tests, lint, formatting and dependency audit before the new persistence schema.
- Run 46698405780 passed tests, Alembic migration and lint on both Python versions and passed dependency audit; formatting failed.
- Formatting failures were corrected in models, decision gate, integrity firewall and tests.
- Latest verified branch commit: e94d1d38bb424dd3a598e341eb2aad023cc40a00. CI run 46702185115 passed on Python 3.11 and 3.12, including all 36 tests per runtime, Alembic upgrade/current, Ruff lint, Ruff formatting and dependency audit.
- Latest CI run 46703503834 passed both Python 3.11/3.12 test-and-lint jobs and dependency audit after entity-scoped Decision Safety Gate changes.
- The CI workflow executes pytest, Alembic upgrade/current against SQLite, Ruff lint, Ruff formatting and pip-audit. The league API tests passed (46 tests total) and migrations passed on both Python versions in run 46704444512; that run failed only Ruff import ordering, which has been corrected in subsequent commits. The latest ingestion commits still require a completed CI run.
- CI passing on SQLite does not constitute production database verification.

## Phase status
| Phase | Status | Current evidence / remaining boundary |
|---|---|---|
| 0 — Access and baseline audit | Baseline inspected | Repository, branches, PR and CI inspected; main untouched. Latest CI run 46702185115 is green. |
| 1 — Data Integrity Firewall | Guarded ingestion foundation implemented; not production complete | Evidence records, provenance, category freshness, provider-ID crosswalk, collision rejection, durable conflicts, canonical player master, source registry and migrations. Provider-neutral NFL injury/transaction ingestion now requires an enabled category-authorized source, canonical player ID and fresh timestamp; it normalizes status, rejects changed-content reuse of a provider record ID, treats exact replays idempotently and persists verified cross-provider conflicts without selecting a winner. Unit tests added; latest CI pending. Replay protection now has a database unique index scoped to provider record identity; concurrent insert losers re-check the winning row through a savepoint. Migration 0003 refuses to proceed if pre-existing duplicate identities are found. Latest migration and replay tests still require CI verification. No live NFL provider client, source authenticity validation, automated retry/backoff, practice participation or inactive feed yet. |
| 2 — League Truth Lock | Domain schema, scoped repository and authenticated read endpoint implemented; provider integration not started | League profiles carry owner/provider/user/league/team/season, config JSON/hash, verification state and retrieval timestamp. API read derives owner scope from a validated JWT subject; caller-supplied owner IDs are ignored. New adversarial API tests are awaiting CI. Yahoo OAuth/import, authoritative config reconciliation, roster/player data, provider credential security and write authorization remain. |
| 3 — Decision Safety Gate | Initial evidence-category gate implemented | Blocks missing, stale, inferred and conflicting critical evidence. League scoring/eligibility, game lock, inactive status and confidence integration remain. |
| 4 — Continuous Regression Lab | CI configured; latest run pending | Tests, migration execution/current, Ruff lint/format and dependency audit run in GitHub Actions for Python 3.11 and 3.12. Latest schema commits require green CI. |
| 5 — Integration Resilience | Not started | No live provider API clients, retries, backoff, idempotency, circuit breaker or outage recovery. |
| 6 — Prediction Proof and Calibration | Initial ledger, source adapter and report service committed; CI verification pending | Added separate forecast/outcome tables, SHA-256 snapshots, pre-kickoff validation, database-level SQLite/PostgreSQL update/delete immutability triggers, source-attributed one-time outcomes, tenant-scoped MAE/RMSE reports, and tests. Added read-only nflverse weekly player PPR CSV adapter with schema/provenance checks, canonical player crosswalk requirement and an explicit final-stat confirmation gate. Only forecasts explicitly marked PPR are scored from nflverse PPR points; custom scoring is excluded. No live feed has yet been fetched, no production database run has been verified, and ranking/start-sit/waiver scoring and calibration remain unimplemented. Forecasts and results now distinguish REG versus POST, and an authenticated tenant-scoped projection-accuracy API endpoint is present. CI must pass before merge. |
| 7 — Autonomous Remediation | Not started | Not implemented. |
| 8 — Controlled Release and Monitoring | Not started | No production hosting, monitoring or release pipeline. |

## Yahoo read-only importer foundation (fixture-driven; CI verification pending)
- Added a provider-specific, read-only parser for decoded Yahoo Fantasy league API payloads. It handles the league response envelope and nested/list-wrapped settings structures used by Yahoo's JSON representation.
- Normalizes league ID, name, season, roster positions, scoring type/categories, team count and playoff configuration into a versioned snapshot.
- Every supported field is marked unknown by default because a decoded fixture alone does not authenticate its source; present values are separately listed as observed. The parser can mark fields verified only when its caller explicitly confirms an authenticated, tenant-bound provider fetch. Missing values are omitted rather than guessed; no historical settings are silently injected.
- Retrieval timestamp is mandatory and timezone-aware. This parser makes no HTTP requests, does not authenticate, and does not persist profiles or tokens.
- Added fixture tests for nested Yahoo payload parsing, roster/scoring/playoff extraction, unknown fields and invalid/missing inputs. The parser is not yet validated against a live Yahoo account response.

## OAuth state implementation update (code added; CI verification pending)
- Added migration 0004 and an OAuth state table with a unique SHA-256 digest, authenticated D.N.A. owner binding, normalized provider key, exact redirect URI, issue/expiry timestamps and consumed timestamp.
- Added a service that generates 256-bit URL-safe random state, returns the raw value only to the caller, persists only its digest, limits state lifetime to at most 10 minutes (5-minute default), requires timezone-aware timestamps and atomically consumes state with a conditional database update.
- Callback validation is bound to owner, provider and exact redirect URI; expired, unknown, replayed or mismatched values fail closed with a generic invalid-state error. A mismatched attempt does not consume the rightful user's state.
- Added tests for digest-only persistence, valid single-use consumption, replay, expiry, owner/provider/redirect mismatch, timezone handling and lifetime limits; migration test includes the new table and downgrade.
- This is OAuth CSRF-state infrastructure only. No Yahoo authorization URL, callback route, token exchange, PKCE verifier handling, encrypted token vault, registered Yahoo app credentials or live Yahoo consent/connection exists. Do not enable the provider until those controls and credentials are in place. Concurrent callback behavior is protected by a conditional update but still requires a database-backed concurrency test on the selected production database.

## Important security boundary
The league profile read route now binds owner scope to the verified JWT subject and returns 404 for profiles outside that scope. This is a first API enforcement point, not a complete authorization boundary: all future reads/writes must use the same dependency, database row-level security, token/session lifecycle, role authorization, and adversarial isolation testing are still required. No live Yahoo, ESPN or Sleeper connection exists and no credentials or league data have been imported. Source registry rows are not proof that a source is connected or authoritative.

## Next build order
1. Obtain a fully green CI run for the latest commits and fix any remaining defects. The prediction-ledger branch must pass tests, migration upgrade/current, lint, formatting and dependency audit before merge.
2. Complete CI verification of database-enforced replay safety; add provider authenticity/authority governance, source health, retries and durable raw-payload provenance.
3. Complete Data Integrity Firewall with practice reports, inactive feed, depth chart, offensive-line and defensive availability coverage; verify target production database choice.
4. Add authenticated tenant boundary and complete Yahoo OAuth/league import; validate Return of the Masters only after explicit provider authorization.
5. Expand Decision Safety Gate to scoring, roster, player eligibility, game locks, inactives and confidence.
6. Build projections/usage/matchup intelligence only after the preceding truth and safety layers pass.
7. Expand the initial prediction ledger into full projection/ranking/start-sit/waiver proof, add independently sourced NFL outcome ingestion and calibration, then complete security operations, integration resilience and controlled release.

A committed test is not a passing test. A passing CI run is not a production deployment. A schema migration file is not proof of production database execution.


## Yahoo integration safety contract (design only)
- First provider target is Yahoo, but no Yahoo account is connected and no OAuth flow has been run.
- Authorization must use the official OAuth authorization-code flow with server-generated, single-use, short-lived `state`; PKCE where supported; exact registered redirect URI matching; strict issuer/token endpoint configuration; and CSRF protection.
- Request only the minimum read scopes needed for league/team/roster/settings import. No lineup or transaction write scopes in the initial milestone.
- Authorization codes and tokens must never be logged, committed, returned to the browser, or stored in plaintext. Use an encrypted token vault with key management, rotation, revocation and tenant-bound token lookup before any live connection is enabled.
- OAuth callback must bind the provider identity to the already-authenticated D.N.A. user; never accept a caller-supplied owner ID. Reject replayed/expired state and mismatched redirect/callback context.
- Import must preserve raw provider identifiers and retrieval timestamps, normalize into a versioned league configuration contract, mark each field verified/inferred/unknown, and retain conflicts rather than silently resolving them.
- Import Return of the Masters (Yahoo league 131831) only after the user completes Yahoo consent. House of Pain (1308208) must remain a separate tenant-scoped league profile.
- This section is an implementation contract, not evidence that OAuth, encrypted storage, or live Yahoo import exists.


## Prediction proof ledger (implementation committed; verification pending)
- Development branch: `feature/prediction-proof-ledger`; based on `foundation/phase-0-1`. Main remains untouched.
- Migration `0005_prediction_proof` creates separate forecast and outcome tables. Forecast rows include owner scope, optional league, season/week, subject, prediction type, predicted value, confidence, model version, evidence snapshot, issue/lock/kickoff times and a SHA-256 digest.
- Forecast capture rejects missing timezone information, issue times at/after kickoff, invalid lock windows, non-finite values and confidence outside [0, 1]. There is no forecast update function in the service.
- Actual outcomes are stored separately, require a post-kickoff retrieval timestamp and source record identity, and are accepted once per prediction. The unique database constraint prevents duplicate outcome rows.
- Initial deterministic projection metrics report count, MAE and RMSE. An empty sample returns null metrics rather than falsely reporting zero error.
- Unit tests cover pre-kickoff capture, timestamp validation, confidence bounds, one-time outcome capture, source timing, digest stability, non-finite values and metric calculations.
- This is still an initial accuracy foundation, not an end-to-end accuracy system. The nflverse adapter has not yet been exercised against a live release, and no automatic scheduled collector, rank correlation, start/sit/waiver success scoring, calibration, report UI/API, or production database verification exists. CI has not yet returned a run for this PR; do not merge or deploy until all checks pass.


## Accuracy proof expansion (2026-12-02; implementation committed, CI pending)
- Added database-enforced immutability for prediction and outcome rows on SQLite and PostgreSQL. Updates/deletes are rejected at the database layer, not merely omitted from service methods.
- Added scoring_format to each forecast snapshot. nflverse PPR points are only eligible to score predictions explicitly marked ppr; custom scoring formats are deliberately skipped until a league-specific scoring calculator is implemented.
- Added read-only nflverse weekly player-stat CSV adapter. It validates required columns, requested season/week, finite PPR points, retrieval timestamp, and source record provenance. nflverse documents nightly player-stat updates and recommends a Wednesday-to-Thursday refresh to include official corrections; the service requires explicit final-stat confirmation before writing immutable outcomes.
- Scoring resolves nflverse provider player IDs through the canonical player crosswalk. Unknown IDs are not guessed or scored.
- Added tenant-scoped projection accuracy report service with optional week/league/position filters and count/MAE/RMSE metrics.
- Added tests for feed parsing/schema drift/non-finite data/timezone, explicit final confirmation, crosswalk matching, PPR-only scoring, tenant isolation and migration-level immutability.
- No live feed request has been executed by this code change, and no CI run has yet verified the branch. No ranking correlation, start/sit, waiver, calibration or UI/API reporting is claimed complete.

- The prediction ledger records REG/POST separately to avoid conflating NFL regular-season and postseason week numbers. A protected GET /v1/accuracy/projections endpoint returns only the authenticated tenant's scored projections with optional week, league and position filters.
