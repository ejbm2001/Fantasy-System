# D.N.A. Weekend Live-Test Readiness

Last reviewed: 2026-12-18

## Goal

Prepare the current D.N.A. integration branch for a controlled test window this weekend. This document distinguishes an application/API smoke test from a true live fantasy-league test. A green CI run alone is not permission to connect production accounts or claim live predictive performance.

## Current state

- Repository: ejbm2001/Fantasy-System
- Pull request: [#9 — D.N.A. integration](https://github.com/ejbm2001/Fantasy-System/pull/9)
- Working branch: integration/phase0-intelligence-reconciliation-2026-12-17
- Keep PR #9 draft and unmerged.
- Do not deploy or write lineup/transaction changes.
- Latest exact-head verification: commit `801fc812c2dd889a38b7ed37c4620510bd817383`; push run [50226925509](https://github.com/ejbm2001/Fantasy-System/actions/runs/50226925509) and PR run [50226930647](https://github.com/ejbm2001/Fantasy-System/actions/runs/50226930647) both completed successfully on this exact SHA. All four jobs passed in each run: Python 3.11, Python 3.12, dependency audit, and PostgreSQL immutability/backup/restore. Each Python job reported **800 passed, 8 skipped, 5 warnings, and 15 subtests passed**. CI starts FastAPI and verifies live HTTP `/health` and `/openapi.json` responses on both Python versions (27 documented paths). Ruff lint/format passed; dependency audit completed successfully; PostgreSQL migrations, immutable proof triggers, and backup/restore parity passed. This is automated disposable-environment API smoke evidence, not a manual local smoke test or live-provider test.
- Prediction timestamps are required to come from verified projection evidence. Caller-supplied lock_at and kickoff_at fields are rejected. A source record without an aware kickoff_at cannot be captured as a pre-kickoff prediction.
- Start/sit requires authoritative source kickoff timestamps for both candidates, ignores caller-supplied lock/kickoff times, and derives the conservative paired decision lock from the earlier kickoff. Missing kickoff evidence blocks capture.
- Projection ingestion rejects timezone-naive kickoff values and rejects conflicting provider kickoff times rather than silently choosing one provider's timestamp.
- Prediction history and detail endpoints derive ownership from the authenticated token. Prediction outcome service requires the owning tenant ID.
- Yahoo disconnect is tenant-scoped. OAuth outage and revoked-refresh-grant tests check that failed refresh does not overwrite stored credentials.
- Migration 0011 adds immutable binary probability forecasts/outcomes. Start/sit capture records an explicit, uncalibrated outscore probability; the authenticated report requires an event type and isolates tenants. Outcome writes require tenant ownership and source/finality metadata, but authoritative final-results ingestion is not yet connected.
- The authenticated probability report currently measures start/sit outscore-event reliability only. A service-level matchup scenario evaluator and tests now exist: it requires complete verified user/opponent lineups and complete joint player-outcome scenarios, and calculates win/tie/loss probabilities without inventing distributions. It is not yet connected to an authenticated API route or a production scenario/distribution generator, so D.N.A. does not yet produce end-to-end matchup win probabilities.

### Team-aware Yahoo roster snapshot and ingestion-service foundation

Implemented on the development branch:
- Added separate append-only `yahoo_team_roster_snapshots` and `yahoo_team_roster_snapshot_players` tables, preserving tenant, Yahoo user, league, season, Yahoo team ID/key, source record, retrieval timestamp, and per-player canonical/provider identities.
- Added strict team-directory parsing that rejects mixed-league team keys, duplicate team identities, missing authenticated team membership, and a directory count that differs from the verified league's configured team count.
- Added append-only persistence that allows the same player to appear on different teams' snapshots without colliding and preserves provider-observed eligibility as unverified.
- Added `ingest_yahoo_league_team_rosters(...)`, a service-level orchestration function that validates the exact league directory, fetches every team roster, checks each response's returned team key, parses all players before the first database insert, and then writes append-only snapshots. A provider fetch/parse/identity failure before persistence produces no partial snapshot set.
- Added migration-level SQLite/PostgreSQL mutation guards, migration lifecycle assertions, PostgreSQL immutability coverage, and automated parser/persistence/ingestion regression tests.

**Authenticated route implemented and CI-verified:** `POST /v1/leagues/yahoo/{league_id}/team-rosters/sync` binds the orchestration service to the authenticated tenant's encrypted Yahoo OAuth token, verified league profile, exact league/team identity, and configured team count. It fetches the team directory and every team roster through the fixed read-only Yahoo API client, parses all teams before inserting, commits only after the complete service returns, and reports provider-parsed snapshots as unverified. API tests cover successful all-team ingestion, team-key mismatch with rollback, unauthenticated access, missing verified team count, stale-profile rejection before token access, expired-token refresh before provider calls, cross-tenant profile isolation, and a provider outage during the authenticated route returning a safe 502 without committing any partial snapshots. Both push and PR CI passed on exact commit `801fc812c2dd889a38b7ed37c4620510bd817383`; each Python job reported 800 passed, 8 skipped, 5 warnings, and 15 subtests passed. This verifies the route against mocked provider responses, not Yahoo entitlement or real provider access. Snapshot state `provider_response_parsed` is deliberately not called complete or lineup-verified.

### Matchup integration — verified opponent roster gate

The service-level matchup scenario evaluator is not a live matchup service. The new team-aware sync route and snapshot tables now provide a separate store for all league teams; the older `LeagueRosterPlayerRow` remains the authenticated user's own-team roster store and must not be reused for opponent snapshots.

**Implemented and CI-verified foundation:**
- Fetch league team metadata using the authenticated tenant's token; validate exact game/league/team keys, configured team count, unique team IDs, and presence of the authenticated user's team.
- Fetch each team's roster through the fixed read-only Yahoo endpoint; treat provider authorization failures as blockers, not as empty rosters.
- Persist append-only snapshots keyed by tenant, Yahoo user, league, season, team ID/key, retrieval timestamp and source record identity. The same player can appear in different team snapshots without identity collisions.
- Resolve player IDs through canonical crosswalks; preserve provider-observed eligibility as unverified.
- Reject incomplete team directories, mismatched team responses, empty rosters, and player-identity failures before committing any partial snapshot set.

**Still required before an authenticated matchup endpoint:**
- Confirm provider access to every league team and roster using a real authorized Yahoo account after developer entitlement is approved. Current CI uses mocked Yahoo responses; entitlement and real provider response shape remain unverified.
- Verify completeness/freshness and same-league configuration hash across all snapshots; add explicit stale-snapshot and refresh policy.
- Verify player position and eligible-position evidence to the standard required for lineup decisions; current team snapshots deliberately mark eligibility unverified.
- Obtain authoritative active lineup, slot assignment, and lock-state evidence. A roster is not a starting lineup.
- Fail closed on incomplete provider pagination, stale snapshots, duplicate identities, mismatched league keys, ambiguous matchups, or missing eligibility.
- Connect complete verified evidence to the joint-outcome generator and matchup evaluator. Keep output explicitly uncalibrated until real pre-kickoff forecasts and independently sourced final outcomes support calibration.

Until these remaining requirements are implemented and tested, the authenticated matchup API and live win-probability feature remain blocked. The safe current capability is the offline synthetic evaluator plus a CI-tested, mocked-provider team-roster ingestion route.

## Yahoo API policy boundary

Yahoo's current access program states that Fantasy Sports API access is read-only. D.N.A.'s initial Yahoo integration must remain read-only: do not attempt lineup, waiver, trade, or roster writes. Any product screen displaying Yahoo-sourced data must show the required “Fantasy data provided by Yahoo Fantasy” attribution, the official Yahoo Fantasy logo without alteration, and a link to Yahoo Fantasy. OAuth consent does not prove API entitlement. See https://sports.yahoo.com/developer/access/ and https://sports.yahoo.com/developer/.

## Hard blockers to a true live fantasy test

1. **Yahoo developer entitlement:** The registered Yahoo app must have Fantasy Sports API access approved. OAuth consent alone is insufficient if Yahoo denies the API scope. Yahoo's current access application describes the API as read-only; product UI displaying Yahoo data must include “Fantasy data provided by Yahoo Fantasy,” the official Yahoo Fantasy logo, and a link back to Yahoo Fantasy.
2. **Real Yahoo identity:** A real consent flow must succeed, the OIDC identity must bind to the authenticated D.N.A. tenant, and token refresh must work.
3. **Verified league truth:** The authenticated Yahoo import can promote a profile only when its OAuth-bound league reference, owned team, and all required settings validate; incomplete imports remain partial. No endpoint should bypass that gate. Both user's leagues must be imported separately and independently reconciled for season, scoring categories, roster positions, bench/IR, waivers and playoff configuration before decisions are enabled.
4. **SportsDataIO entitlement and operator activation:** The protected operations API can register the source disabled, enable it only when both the operations key and provider API key are configured, and disable it again. Enabling is an explicit operator action, not proof of NFL entitlement. SportsDataIO's public API documentation states that its free trial is limited to the UEFA Champions League; NFL feeds require an appropriate NFL subscription. See the [NFL API documentation](https://sportsdata.io/developers/api-documentation/nfl).
5. **Live NFL projection and schedule evidence:** An enabled, authorized provider must supply current player projections with exact player identity, week, season type, scoring format, retrieval time and authoritative kickoff timestamp. The SportsDataIO player-game projection feed exposes GameDate; the ingestion adapter converts its documented Eastern Time value to UTC. Missing GameDate blocks pre-kickoff prediction capture. No source may be represented as live if it is a fixture.
6. **Results-feed finality is not proven:** The current nflverse player-week CSV adapter supplies player statistics and provenance, but its parsed contract does not carry an authoritative per-game final-status signal. A successful download and a populated week are not proof that every game is final or that corrections have settled. The endpoint is preview-only; scoring remains blocked until a separately verified final-game/results authority and a controlled correction policy are implemented and tested.
7. **Real outcomes:** Accuracy claims require independently sourced final results, captured after kickoff. Synthetic fixtures must never be included in real-world accuracy metrics.

If any blocker remains, run only the synthetic/API acceptance track and label it accordingly. Do not claim a real Yahoo league or live NFL prediction test.

## SportsDataIO operator controls

- Register: POST /v1/operations/sportsdataio/source/register (creates a disabled source).
- Enable: POST /v1/operations/sportsdataio/source/enable (requires DNA_OPERATIONS_KEY and SPORTSDATAIO_API_KEY).
- Sync: POST /v1/operations/sportsdataio/nfl/sync (requires the operations key, an enabled source, and a valid NFL subscription).
- Emergency disable: POST /v1/operations/sportsdataio/source/disable.
- A successful enable response is not proof of data entitlement. The first actual NFL feed request must succeed before source coverage can be considered active.


## Weekend test sequence

### Gate 0 — exact-head CI

- [x] Confirm exact branch head `801fc812c2dd889a38b7ed37c4620510bd817383` on `integration/phase0-intelligence-reconciliation-2026-12-17`.
- [x] Confirm completed green push and PR workflows on that exact SHA: [push run 50226925509](https://github.com/ejbm2001/Fantasy-System/actions/runs/50226925509) and [PR run 50226930647](https://github.com/ejbm2001/Fantasy-System/actions/runs/50226930647).
- [x] Confirm all four jobs pass in both runs: Python 3.11, Python 3.12, dependency audit, PostgreSQL immutability/backup/restore.
- [x] Confirm CI starts the API with disposable SQLite settings and validates live `/health` and `/openapi.json` responses on both Python versions.
- [x] Confirm Ruff lint/format and migrations are included in the Python jobs.
- [x] Review exact-head job logs: each Python version reported 800 passed, 8 skipped, 5 warnings, and 15 subtests passed; migrations, Ruff lint/format, dependency audit, PostgreSQL immutability, and backup/restore checks completed successfully.
- [x] Verify Yahoo team-roster sync rejects stale league profiles before token access, refreshes expired access tokens before provider calls, does not expose another tenant's league profile, and returns a safe 502 with no partial snapshots when the provider fails mid-sync (tests/test_yahoo_roster_api.py).
- [x] Verify missing source kickoff, timezone-naive kickoff, caller-supplied future timestamps, post-kickoff capture, and conflicting provider kickoff timestamps are covered by regression tests.

### Gate 1 — isolated local/API smoke test

Use a disposable checkout/database and a local `.env`; never point these commands at production. Generate fresh local-only secrets, do not copy real credentials into shell history or commit them.

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
```

Populate `.env` from `.env.example` with a unique local `JWT_SECRET` (at least 32 characters) and a fresh `OAUTH_TOKEN_ENCRYPTION_KEY` generated with the command shown in `.env.example`. Leave Yahoo and SportsDataIO credentials blank for the synthetic-only pass.

```bash
export DATABASE_URL="sqlite:///./dna_smoke.db"
alembic upgrade head
alembic current
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

In a second terminal:

```bash
curl --fail http://127.0.0.1:8000/health
curl --fail http://127.0.0.1:8000/openapi.json -o /tmp/dna-openapi.json
pytest
```

Then execute the tenant/authentication checks below against the disposable database. Stop the local server and discard the smoke database after the run.

- [ ] Use a disposable local/test database, never production data.
- [ ] Run migrations from an empty database and verify current Alembic head.
- [ ] Run /health and API OpenAPI generation manually against a clean local disposable environment (automated CI coverage now passes).
- [ ] Verify unauthenticated prediction list and Yahoo disconnect return 401.
- [ ] Verify Alice can read only Alice's prediction records; Bob's prediction ID returns 404.
- [ ] Verify duplicate prediction keys return 409.
- [ ] Verify caller-supplied timestamps are rejected and source-supplied kickoff time is persisted.
- [ ] Verify missing, stale, inferred, conflicting, or timestamp-less projection evidence blocks capture.
- [ ] Verify a source kickoff time in the past blocks capture.
- [ ] Verify Yahoo disconnect removes only the authenticated tenant's selected Yahoo connection.
- [ ] Verify refresh outage and invalid_grant do not overwrite stored credentials.
- [ ] Verify league IDs and settings remain isolated across tenants and across multiple leagues owned by one tenant.

### Automated acceptance coverage confirmed in the latest CI run

- [x] CI launches Uvicorn and uses `scripts/ci_api_smoke.py` to verify HTTP health response fields, healthy process status, OpenAPI 3.x metadata, API title, and required `/` and `/health` paths. This is a disposable CI runtime check, not provider connectivity or the separate manual local smoke sequence.

The following test coverage exists in the repository and was included in the 800-pass Python test runs on both Python versions. This is automated test evidence, not a substitute for manually running the disposable-environment smoke sequence above.

- [x] Process health endpoint returns the expected status and integrity-policy version (tests/test_health.py).
- [x] Prediction list/detail authentication and tenant scoping; unauthenticated prediction list rejected; prediction capture requires verified league truth (tests/test_league_api.py).
- [x] Same provider league ID remains isolated across tenants; two leagues owned by one tenant retain separate team/configuration identities (tests/test_league_api.py).
- [x] Yahoo disconnect is authenticated and revokes only the authenticated tenant's connection; Yahoo OAuth authorize requires authentication (tests/test_yahoo_oauth_api.py).
- [x] OAuth tokens are encrypted at rest and tenant-scoped on lookup/revocation (tests/test_oauth_token_vault.py).
- [x] Projection evidence rejects stale/future, wrong-scoring-format, unavailable-week, unverified/disabled-source, identity-mismatched and conflicting records (tests/test_projection_evidence.py).
- [x] Probability forecast migration creates immutable forecast/outcome tables; PostgreSQL tests verify both new proof tables reject update/delete and backup/restore preserves all eight proof-table triggers.
- [x] Authenticated probability calibration report requires a supported event type and returns only the authenticated tenant's forecasts; start/sit capture records its explicit outscore probability (tests/test_probability_forecasts.py, tests/test_league_api.py).
- [x] SportsDataIO source registration is disabled by default; enable/disable are explicit operator actions; sync is gated by credentials and source state (tests/test_sportsdataio_operations.py).
- [x] Synthetic football explanation scenarios cover role changes, kicker weather/health, D/ST matchup evidence, waiver context, assumptions and stale availability (tests/test_synthetic_football_scenarios.py).
- [x] New offline synthetic decision-flow acceptance composes verified synthetic league truth, server-side roster eligibility, start/sit comparison and joint-scenario matchup evaluation; it verifies the uncalibrated probability boundary and fail-closed behavior for partial roster verification (tests/test_synthetic_decision_flow.py).
- [x] Cross-tenant decision-capture regression proves that Alice cannot borrow Bob's verified Yahoo league profile when both present the same provider league ID; both start/sit and waiver capture reject the request and persist no decision (tests/test_league_api.py).
- [x] Yahoo roster API enforces tenant ownership, verified profile state, stored Yahoo game/league/team identity, fresh league-profile timestamps, encrypted-token availability, exact canonical player crosswalks, and non-empty atomic roster refresh (tests/test_yahoo_roster_api.py, tests/test_roster_eligibility.py).
- [x] Yahoo league import and roster retrieval reject tokens with missing expiry and reject refresh responses that do not provide a valid future expiry (tests/test_yahoo_league_endpoint.py, tests/test_yahoo_roster_api.py).

Still not executed as a manual Gate 1 run: a clean disposable database migration/smoke session against a running API, two-user API requests against that running instance, and end-to-end refresh/disconnect against a real Yahoo account. Those remain separate checklist items and must not be marked complete from unit tests alone.

### Gate 2 — synthetic football decision test

- [ ] Label every fixture SYNTHETIC; keep fixtures out of live feeds and accuracy reports.
- [ ] Exercise all supported positions and league scoring formats.
- [ ] Exercise injury/transaction cascades, coaching changes, role/usage changes, defensive weaknesses, game script, Vegas environment, weather, schedule and divisional context.
- [ ] Exercise opponent roster/transaction intelligence and true blocking-move opportunity cost.
- [ ] Exercise top-five waiver ranking only when the player pool, league scoring, roster, waiver rules and current availability are complete; otherwise return blocked/unknown.
- [ ] Confirm every recommendation includes evidence, source, timestamp, confidence, risk, alternatives and explicit unknowns.
- [ ] Confirm no recommendation is issued for a played, ruled-out, bye-week or unavailable player.

### Gate 3 — live Yahoo/NFL test (only if every external prerequisite is satisfied)

- [x] Implement and CI-test authenticated league team discovery plus tenant-scoped all-team roster snapshots against mocked provider responses; real Yahoo entitlement and provider access remain blocked pending approval.
- [ ] Verify both sides' complete roster snapshots and starting-lineup/eligibility evidence before exposing any matchup endpoint.

- [ ] Obtain successful Yahoo developer entitlement and real user consent.
- [ ] Confirm the Yahoo identity and token are bound to the correct D.N.A. tenant.
- [ ] Import both Yahoo leagues and compare all provider-returned settings with the expected league profile; do not infer missing fields.
- [ ] Keep each league partial until all required fields and the scoring-format mapping are validated.
- [ ] Confirm a current NFL projection/schedule source is enabled and independently validated.
- [ ] Capture one harmless read-only prediction for a future game and inspect its source provenance, retrieval timestamp, scoring format, league configuration hash and kickoff timestamp.
- [ ] Confirm the capture appears only in the correct tenant and league.
- [ ] Keep weekly results preview read-only. Do not score from nflverse player-week CSV rows alone; wait for an independently verified final-game/results authority and explicit controlled scoring workflow.
- [ ] No lineup, waiver, trade, or other write action during the initial live test.

## Weekend decision

- **Green:** exact-head CI passes and all Gate 1/2 checks pass. This authorizes only controlled synthetic/API acceptance testing.
- **Amber:** CI passes but Yahoo entitlement, real account consent, verified league truth, or live NFL evidence is missing. Continue synthetic testing; do not call it a live fantasy-league test.
- **Red:** any CI failure, tenant-isolation failure, evidence-integrity failure, stale/future timestamp acceptance, or league mixing. Stop testing and fix before proceeding.

## Required completion ledger

Record each test as one of: implemented, executed-and-passed, failed, blocked by external provider, or not yet tested. Record the exact commit SHA and CI run URL. A module, test file, or passing unit test is not proof that the corresponding live integration is operational.

## Non-negotiable safety boundaries

- Keep PR #9 unmerged and undeployed.
- Use disposable test data for synthetic acceptance.
- No real roster/lineup/waiver/trade writes.
- Do not expose OAuth tokens, credentials, or raw provider secrets in logs.
- Never promote partial or inferred league settings to verified.
- Never claim real-world forecast accuracy without pre-kickoff predictions and independently sourced outcomes.
