# D.N.A. System Acceptance Audit — 2026-12-07

## Audit scope and release boundary

- Repository: `ejbm2001/Fantasy-System`
- Default branch: `main`
- Audit branch: `acceptance/phase-0-audit-2026-12-07`
- Audit base: recommendation-explanation feature head `8c83e93c2276fbfd205b01d0d59183549954f5e4`
- This audit is documentation and acceptance tracking only; it does not merge branches, deploy, connect external accounts, or change production data.
- Pull requests #1, #2, #5 and #6 are open and unmerged; #6 is this acceptance audit.
- Repository visibility is public. The privacy decision and any future handling of real user data require explicit review.

## Phase 0 — access and baseline: PASS

Verified directly against GitHub on 2026-12-07:

- Repository exists and is accessible under the user-selected owner `ejbm2001`.
- Default branch is `main`.
- Three active development pull requests are open:
  - #1 foundation / data integrity
  - #2 prediction proof ledger
  - #5 recommendation explanation engine
  - #6 Phase 0 acceptance audit
- The audited feature base is PR #5 head `8c83e93c2276fbfd205b01d0d59183549954f5e4`.
- No merge or deployment was performed as part of this audit.

## CI evidence — exact commit verification

The foundation, proof, recommendation-explanation and acceptance-audit heads have successful GitHub Actions runs:

| Scope | Exact commit | Run | Result |
|---|---|---:|---|
| Foundation PR #1 | `2a19cf7683e48b5613469d1d22928d5a18ca3e06` | 46946888658 | PASS |
| Prediction proof PR #2 | `8f1d18c0a7fae647009f00deb2effb0faea452c9` | 46975049237 | PASS |
| Recommendation explanation PR #5 | `8c83e93c2276fbfd205b01d0d59183549954f5e4` | 47652681658 | PASS |
| Acceptance audit PR #6 baseline | `812d72ab32e06c967137bf53b2c2d3332b3ea4af` | 47864610603 | PASS |
| Decision engine + acceptance branch PR #6 | `dacb1f97b8c14648f825b0f069f4caaed8078f98` | 47865827958 | PASS |
| PostgreSQL acceptance + final formatting PR #6 | `341fb64ec21bde9e99b6966a0cd41411b6fcb1d4` | 47866478758 | PASS |

For PR #5, all three jobs completed successfully: Python 3.11 test-and-lint, Python 3.12 test-and-lint, and dependency audit. Both Python jobs completed the test, Alembic upgrade/current, Ruff lint, and Ruff formatting steps. The run is tied to the exact PR #5 head SHA above. The earlier acceptance baseline run `47864610603` passed 173 tests on both Python versions. The decision-engine run `47865827958` passed 185 tests on Python 3.11 and 3.12. The latest acceptance run `47866478758` completed successfully on exact branch head `341fb64ec21bde9e99b6966a0cd41411b6fcb1d4`: 185 tests passed and one PostgreSQL-only test was skipped in each Python matrix job; Alembic migrations, Ruff lint, formatting (81 files), and dependency audit passed. Its dedicated PostgreSQL 16 job applied migrations through `0008_waiver_decisions` and passed one integration test proving all six immutable proof-table triggers reject UPDATE and DELETE operations. The PostgreSQL job ran against a disposable CI database, not a production database.

Important verification boundary: the foundation and proof runs verify their respective commits, not the combined PR #5 head. PR #5 is based on the proof branch, so a green run on its exact head provides the strongest current combined-feature CI evidence. CI uses SQLite; it is not production PostgreSQL verification.

## Implementation inventory observed in the audited tree

The audited commit contains:

- FastAPI application and authenticated identity/league API foundation.
- Evidence provenance, freshness/conflict handling, canonical player identity and tenant-scoped league persistence primitives.
- Decision evidence gate and integrity firewall.
- Yahoo read-only API client, parser/import services, OAuth state and encrypted token vault primitives.
- Prediction ledger, nflverse PPR results adapter and projection accuracy reporting.
- Ranking accuracy reporting.
- Start/sit counterfactual capture and scoring.
- Waiver add/drop decision capture and horizon-based outcome reporting.
- Recommendation explanation schema/service and start/sit/waiver capture enforcement.
- A pure start/sit comparison service that calculates expected point differential, P10/P90 uncertainty bounds and an explicitly uncalibrated player-versus-player outscoring probability; it refuses stale projections, stale league truth, unverified eligibility, failed safety gate, or post-lock comparisons.
- Automated test modules covering these components; current SQLite-backed suite has 185 passing tests and one PostgreSQL-only skip on Python 3.11 and 3.12. A separate PostgreSQL 16 job passes its dedicated immutability test.
- Alembic migrations through revision 0008 in the audited feature tree.

A separate `feature/comprehensive-football-intelligence` branch contains an earlier pure-Python evidence/report builder and unit tests. It is not integrated into the FastAPI decision flow and does not fetch live NFL, weather, roster, standings or waiver data. It is therefore treated as a prototype/specification reference, not as a live intelligence engine or verified part of this acceptance stack.

This is an implementation inventory, not proof that every integration is live or production-ready.

## Acceptance matrix

| Area | Status | Evidence / remaining work |
|---|---|---|
| Phase 0 access and baseline | PASS | Repository, default branch, PR states, exact commits and CI runs verified. |
| Python 3.11/3.12 CI | PASS | Exact relevant heads have green Actions runs. |
| Automated migration check | PASS in CI | Alembic upgrade/current succeeds in CI on SQLite. |
| Lint, format and dependency audit | PASS in CI | Green checks on the exact heads listed above. |
| Tenant isolation | PARTIAL | Tenant-scoped predicates and regression tests exist; requires adversarial security review and production DB controls. |
| Data integrity / evidence firewall | PARTIAL | Core primitives exist; live source authenticity, operational ingestion and provider conflict handling remain. |
| League Truth Lock | BLOCKED for live use | Yahoo OAuth consent/code exchange/refresh, identity binding, immutable roster/config import and authoritative verification remain. |
| Yahoo integration | BLOCKED for live use | Read-only client/parser and token vault primitives exist; no registered/approved app credentials or completed live authorization/import. |
| Decision Safety Gate | PARTIAL | Evidence-category gate exists; must be connected to authoritative current injuries, inactives, transactions, roles, matchups and league truth before recommendations can be considered live-safe. |
| Recommendation explanation | PASS for captured start/sit/waiver API contract in CI | This is a reporting/validation layer; it is not a live data collector or full recommendation engine. |
| Start/sit comparison calculation | PASS for isolated calculation and safety tests | Expected points edge, uncertainty interval and uncalibrated head-to-head probability are implemented; not yet wired to a server-derived evidence/eligibility pipeline or historical calibration. |
| Projection/ranking proof | PARTIAL | Reporting and result adapter exist; actual pre-kickoff forecast capture pipeline, live collection, adequate samples and calibration must be demonstrated. |
| Start/sit proof | PARTIAL | Paired decision capture/scoring exists; verified league profiles and authoritative eligibility/outcome feeds are prerequisites for real decisions. |
| Waiver proof | PARTIAL | Add/drop capture and horizon outcomes exist; live waiver pool, acquisition and verified league/result feeds remain. |
| Live NFL data | BLOCKED | No activated live NFL provider with verified source authenticity, injury/practice/inactive, depth-chart, usage and transaction feeds. |
| Yahoo league discovery/import | IMPLEMENTED; CI PENDING | Added GET-only logged-in-user league/team API clients, strict game-key validation, extraction of league/team IDs, and authenticated `POST /v1/yahoo/leagues/import`. Imported profiles remain `partial`; this is not live-provider verification until Yahoo approval and end-to-end tests. |
| Weather/kicker gate | BLOCKED for live recommendations | The explanation contract can require weather evidence, but no live stadium-specific weather integration is activated. |
| PostgreSQL migrations / immutable proof records | PASS in disposable CI database | PostgreSQL 16 migrations through revision 0008 pass; a dedicated test verifies all six proof-table triggers reject UPDATE and DELETE. Production hosting, concurrency/load, backup/restore and operational database controls remain unverified. |
| Security acceptance | NOT COMPLETE | No independent penetration test, complete authorization audit, production KMS/key rotation, rate limiting, audit logging or production secret management evidence. |
| Deployment / monitoring | NOT STARTED | No production deployment or operational monitoring is claimed. |

## Required next acceptance work

1. Add an explicit adversarial tenant-isolation test matrix: cross-user reads/writes, cross-league access, token ownership, forged owner IDs, and concurrent requests.
2. Extend PostgreSQL acceptance to concurrent scoring, rollback/recovery, backup/restore and production-like operational controls; migrations and six immutable proof-table triggers now pass disposable PostgreSQL CI.
3. Complete live Yahoo authorization validation and end-to-end league/settings/roster import. The authorization-code flow, state/PKCE, ID-token validation, encrypted token storage and refresh rotation are implemented; authenticated logged-in-user league/team discovery and a tenant-scoped import endpoint are now wired, but the latest CI run is pending and no live Yahoo authorization has been performed.
4. Add provider-backed NFL data adapters with source authenticity, source timestamps, freshness limits, retries/backoff, durable raw provenance and conflict handling.
5. Wire the Decision Safety Gate to verified league truth and current football evidence; fail closed on missing or stale critical facts.
6. Demonstrate pre-kickoff capture for projection, ranking, start/sit and waiver decisions, then independently score finalized outcomes.
7. Expand accuracy evaluation to calibration, ranking cohorts, start/sit counterfactuals, waiver horizons, and model/version comparisons using sufficient samples.
8. Complete security review, monitoring, alerting, backup/restore and controlled-release controls before any real-user launch.

## Acceptance rules

- A committed test is not a passing test.
- A passing SQLite CI run is not proof of PostgreSQL or production behavior.
- A parser or API client is not a connected provider.
- A forecast metric is not evidence of decision improvement without verified pre-event predictions and independent outcomes.
- No phase is marked complete without implementation evidence and executed acceptance tests.
- Do not merge or deploy without explicit authorization.


## 2026-12-07 implementation update

- Added adversarial Yahoo OIDC tests for wrong issuer, expired ID token, untrusted signing key, and tenant binding.
- Added Yahoo logged-in-user league and team discovery API clients using the documented user-scoped endpoints.
- Added strict extraction of Yahoo league keys and team keys; malformed identifiers are ignored/rejected.
- Added authenticated tenant-scoped `POST /v1/yahoo/leagues/import`. It discovers the connected Yahoo account's leagues and teams, fetches each league's settings, and stores profiles as `partial`, never `verified`.
- The latest CI workflow for this code change is pending at the time of this update. No test pass is claimed for these newest changes.
- Yahoo's current developer documentation says private Fantasy API access must be enabled through the application's Fantasy Sports API permission selection. The OAuth implementation retains `openid` for ID-token identity; it does not guess an undocumented Fantasy API scope string.
- No Yahoo live authorization has been tested because application approval/credentials are not yet confirmed.


## 2026-12-07 endpoint acceptance-test update

- Added FastAPI endpoint tests for cross-tenant Yahoo token isolation, ambiguous multiple-account rejection, successful league/team association, missing owned-team identity, and provider-failure rollback with sanitized errors.
- Tightened league/team discovery parsing so game-key segments must be `nfl` or numeric; malformed provider keys are ignored rather than passed onward.
- Added regression coverage for malformed game-key segments.
- These are committed tests, not yet executed evidence. The latest exact commit is `aff7b1f0395732fa11436140d1ee7f5cb7eaf9b9`; no matching GitHub Actions run is currently visible. Do not claim this test set passes until CI executes successfully.
- No merge, deployment, Yahoo account connection, or production data operation occurred.


## 2026-12-07 CI results and lint correction

- Workflow run `47872584023` executed the new endpoint suite at commit `4c88dc6854c4cda41b3e693c85360c11a108c986`.
- Python 3.11 and Python 3.12 test steps both completed successfully; the Python 3.11 log reports **214 passed, 1 skipped**. Both migration steps passed.
- The dedicated PostgreSQL 16 immutability job passed, and the dependency audit passed.
- The run failed at Ruff lint because the new import ordering and two pre-existing/newly exposed line lengths in the Yahoo integration changes needed correction. Those source formatting corrections were committed as `17f34652763d0c73d0ea87912db1138a7d42ef5e` and `ebec429e74dd2cfc1048c0bf95bfe41d4d809bc1`.
- A fresh workflow was triggered for `ebec429e74dd2cfc1048c0bf95bfe41d4d809bc1`; its result is pending. No full CI pass is claimed until that run completes.


## 2026-12-07 Decision Safety Gate enforcement

- Added a persisted-evidence adapter that evaluates each canonical player independently against current verified player identity, team assignment, injury, game status, transaction, depth-chart, and projection evidence.
- Evidence can satisfy the gate only when its provider is present in the source registry, the source is enabled, and the source explicitly supports that evidence category. Unregistered, disabled, or out-of-scope sources are downgraded to unknown and cannot satisfy a required category.
- Wired the gate into start/sit and waiver decision capture endpoints. Both compared players must pass; otherwise the endpoint returns HTTP 409 with player-specific blocking reasons and does not capture the decision.
- The immutable decision evidence snapshot now includes the gate results and evaluation timestamps.
- Added persistence-level tests for complete evidence, missing categories, cross-player isolation, stale evidence, inferred evidence, conflicting verified claims, and disabled sources.
- Important limitation: Yahoo imports still remain `partial`, and there is no live NFL evidence ingestion pipeline connected yet. Therefore the gate is intentionally expected to block real decision capture until trusted, enabled sources populate the required evidence. The existing recommendation-explanation coverage is a separate check and does not independently verify source truth.
- Implementation is committed on the acceptance branch; CI for the newest commit is not yet confirmed. No merge or deployment occurred.


## 2026-12-07 NFL evidence ingestion expansion

- Expanded the guarded NFL evidence normalizer to support all seven player decision categories required by the Decision Safety Gate: player identity, team assignment, injury, game status, transaction, depth chart and projection.
- Added category-specific validation for canonical player-name agreement, recognized NFL team codes, availability/game-status enums, transaction states, depth-chart roles, and finite non-negative numeric projections.
- Freshness now uses the shared category policy in `integrity_firewall.py`, rather than a separate two-category hard-coded window.
- Added positive coverage for all seven categories and rejection tests for invalid team, depth-chart, identity and projection claims.
- Added an assertion that successful waiver decisions retain the gate results for both compared players in their immutable evidence snapshot.
- This remains a guarded persistence service, not a live NFL provider adapter: no provider API is currently authenticated or connected, and no NFL data is being fetched automatically. A source must be enabled and explicitly authorized for each category. Real recommendations remain blocked until trusted current evidence is populated.
- Latest implementation commit at this point: `1cf308c9f573cf699ddd9bfa55a9c3c947c8f9ec`. CI was queued/pending; no passing result is claimed yet.
- No merge or deployment occurred.


## 2026-12-07 NFL provider operational-control update

- Added a SportsDataIO source-registration helper and operations-only registration endpoint. A newly registered provider remains disabled; the helper validates existing category coverage and does not silently change an existing enabled state.
- Added a bounded one-batch NFL sync endpoint protected by the dedicated `DNA_OPERATIONS_KEY` header. Ordinary fantasy-user authentication is not sufficient to trigger global ingestion.
- The sync endpoint requires an explicit season, week and transaction date, commits only after the full ingestion service returns, and rolls back on provider, mapping, registry or configuration failures. Provider diagnostics and credentials are not returned to callers.
- Added endpoint tests for missing/wrong operations credentials, disabled-by-default registration, preservation of an already enabled registry entry, season validation, successful one-batch execution, disabled-source rejection and sanitized rollback behavior.
- Added a non-confirming evidence-state regression: `not_reported` and `not_declared_inactive` are stored with non-verified evidence states and cannot satisfy the persisted Decision Safety Gate.
- CI workflow runs for the latest operations changes are pending at the time of this note. No full CI pass is claimed until both Python versions, migrations, PostgreSQL immutability and dependency audit complete successfully on the exact latest commit.
- The endpoint is not a scheduled job and does not prove a live SportsDataIO connection. Live operation still requires a suitable NFL subscription, protected `SPORTSDATAIO_API_KEY`, a reviewed and explicitly enabled source-registry entry, canonical provider-ID crosswalk coverage, and a valid `DNA_OPERATIONS_KEY`.
- No merge, deployment, provider activation, live API request or production data operation occurred.


## Recorded NFL feed replay harness — added 2026-12-07

The acceptance branch now includes a deterministic, offline SportsDataIO-shaped replay test:

- Six JSON fixtures under `tests/fixtures/sportsdataio/2026REG-week14/` cover player profiles, player details, injuries, depth charts, transactions, and weekly projections.
- The fixture README explicitly labels the records synthetic. They are not captured NFL data and must not be used for fantasy recommendations.
- `RecordedSportsDataIO` replays the fixtures through the production ingestion adapter without credentials or network access.
- The test fixes the retrieval timestamp and checks fetch order, explicit player crosswalk resolution, all seven required evidence categories, normalized trade/injury/depth/status/projection values, source attribution, payload hashes, and zero conflicts/unmapped players.
- Existing negative tests continue to cover unknown crosswalks, conflicting team claims, missing injury/inactive certainty, disabled sources, malformed feed rollback, and missing provider credentials.

Verification boundary: the harness has been committed, but its newest commit's GitHub Actions run is still pending. It is not marked passed until both Python test/lint jobs, PostgreSQL immutability, and dependency audit complete successfully. This is replay-based adapter validation only—not a live SportsDataIO subscription/API test, not production NFL data validation, and not evidence of calibrated fantasy projections.


## 2026-12-08 kicker evidence hardening

- Review found that the recommendation-explanation contract allowed a caller to set `weather_relevant=false` for a kicker recommendation. This could bypass the required stadium-weather evidence.
- Updated the explanation gate so kicker recommendations always require weather evidence, regardless of the caller's weather flag.
- Kicker recommendations now also require current evidence with acceptable status: weather must be verified or a sourced projection; kicker health, offensive availability and defensive availability must be verified. Missing, unknown, assumed, or merely projected health/availability cannot satisfy these gates.
- Added regression tests for the weather-flag bypass, unknown weather, unknown kicker/team availability, and the positive path with current verified evidence.
- Latest implementation/test commit: `9f5450f72c7901d9d79d9bd35a6da1442635bd6d`. GitHub Actions runs `47949808813` and `47949798957` were queued/pending when this note was written. The prior exact-head acceptance run `47949088036` passed all four jobs (Python 3.11, Python 3.12, dependency audit, and PostgreSQL 16 immutability). Do not claim the new kicker tests pass until CI completes on `9f5450f`.
- This hardening does not create a live weather feed or a live kicker-ranking engine. It enforces the contract when a kicker explanation is evaluated; provider-backed weather and NFL availability remain external prerequisites.
