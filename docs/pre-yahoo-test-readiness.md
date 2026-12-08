# D.N.A. Pre-Yahoo Test Readiness Plan

Last reviewed: 2026-12-07

## Purpose

Complete and verify as much of D.N.A. as possible without Yahoo developer approval. Yahoo approval is required only for real Yahoo consent, authenticated account identity, and live league/settings/roster synchronization. It is not required to test the decision engine, evidence rules, league configuration model, prediction ledger, simulated football scenarios, or most security and regression behavior.

## Current repository baseline

- Repository: `ejbm2001/Fantasy-System`
- Working branch: `acceptance/phase-0-audit-2026-12-07`
- Work remains on development/acceptance branches. Do not merge or deploy without explicit authorization.
- Last fully green acceptance baseline: commit `341fb64ec21bde9e99b6966a0cd41411b6fcb1d4`, GitHub Actions run [47866478758](https://github.com/ejbm2001/Fantasy-System/actions/runs/47866478758): 185 tests passed on Python 3.11 and 3.12; migrations, Ruff, dependency audit and a separate PostgreSQL 16 immutability job passed.
- The earlier Yahoo endpoint and formatting runs above are historical failures/cancellations; they are superseded by the current green acceptance run below.
- Yahoo OAuth authorization-code flow, one-time state, PKCE, OIDC ID-token validation, encrypted token storage, refresh-token rotation, logged-in-user league/team discovery, and authenticated league import are implemented with fixture tests. No real Yahoo app authorization or live Yahoo account import has been performed. Imported league profiles remain partial until authoritative settings are reconciled.
- Latest verified code head: `8b1c1d317442b75076783a56f343ec7462ee63de`. GitHub Actions run [47913181624](https://github.com/ejbm2001/Fantasy-System/actions/runs/47913181624) passed: Python 3.11 and 3.12 each report **306 passed, 1 skipped**; database migrations, Ruff lint, Ruff formatting, dependency audit, and the PostgreSQL 16 immutable-proof-record job all passed. This is acceptance-branch verification only; it does not establish live Yahoo authorization, production deployment, or real-world forecast accuracy.
- Synthetic scenario coverage includes cross-position/scoring/gating tests in `tests/test_decision_scenarios.py`; distinct synthetic league profiles and tenant-scoped waiver add/drop proof capture in `tests/test_league_api.py`; playoff horizon priorities in `tests/test_playoff_strategy.py`; and roster eligibility, stale snapshot, wrong-slot, cross-tenant, and dropped-player refresh cases in `tests/test_roster_eligibility.py`.
- Added `app/services/playoff_strategy.py`: a pure league-configuration planner that labels preparation, bye, must-win and conditional championship weeks. It does not analyze player schedules, rank waiver players, or predict who advances.
- Added migration `0010_league_roster_eligibility` and `app/services/roster_eligibility.py`. An OAuth-bound Yahoo roster fetch now persists a tenant/league/season-scoped roster snapshot. Start/sit capture ignores caller-supplied eligibility booleans, checks both players against that server-held snapshot, checks the requested slot exists in verified league settings, enforces a six-hour snapshot freshness limit, and stores the server-generated roster evidence rather than the caller's roster snapshot. Refresh replaces the complete roster snapshot so dropped players cannot remain eligible. These changes are covered by tests, but no real Yahoo OAuth fetch has yet been performed because app approval is pending.

## Work that can be completed without Yahoo

### A. Security and tenant isolation

- [ ] Build adversarial tests for cross-user league reads/writes, cross-league roster access, token ownership, forged owner IDs, duplicate provider accounts, replayed OAuth state, expired state, and cross-tenant decision/outcome writes.
- [ ] Verify every API route derives owner identity from authenticated claims; no caller-supplied owner identifier may authorize access.
- [x] Add PostgreSQL simultaneous-request tests for identical start/sit and waiver decision capture, start/sit outcome scoring, waiver outcome recording, and duplicate evidence ingestion. The tests synchronize independent sessions after their initial reads and verify idempotent single-row results.
- [x] Add PostgreSQL simultaneous-session coverage for player-identity crosswalk ingestion. Identical provider/player mappings return the same row and store only one record.
- [ ] Extend concurrency coverage to remaining provider/league ingestion paths beyond evidence and player-identity crosswalks.
- [x] Add PostgreSQL transaction rollback/recovery acceptance: a unique-constraint failure rolls back the entire failed transaction, leaves no partial record, and the same connection successfully completes a later transaction.
- [x] Add PostgreSQL backup/restore acceptance using a disposable database. CI creates a PostgreSQL 16 custom-format dump, restores it into a separate database, and compares Alembic version, six proof-table row counts, and all six immutability triggers.
- [x] Add database-level uniqueness regression tests for duplicate start/sit decisions, start/sit outcomes, waiver decisions, and waiver outcomes by horizon. These tests directly exercise database constraints; they do not prove simultaneous-request concurrency. Current PostgreSQL CI proves migrations and immutability triggers only; it does not prove concurrency, backup/restore, or production operations.
- [ ] Document production secret management, key rotation/recovery, rate limiting, audit logging, and authorization review as release blockers.

### B. Synthetic football test environment

Create clearly labeled synthetic fixtures, never represented as live NFL data, for:
- [ ] Players, canonical IDs, NFL teams, positions, roster eligibility and provider-ID crosswalks.
- [ ] League profiles with different scoring systems, roster slots, bench/IR rules, waivers, playoff weeks, and independent league identities.
- [ ] Weekly schedules, kickoff/lock times, bye weeks, opponent defenses and game environments.
- [ ] Injury statuses, practice participation, inactives, transactions, depth-chart movement and conflicting/stale claims.
- [ ] Usage: snaps, routes, targets, carries, red-zone work, workload changes, offensive-line availability and supporting personnel.
- [ ] Opponent weaknesses: pressure, sacks, coverage, rush defense, tight-end coverage, explosive plays and red-zone defense.
- [ ] Stadium-specific weather scenarios for kickers and outdoor games: wind/gusts, precipitation, temperature and indoor/outdoor status.
- [ ] Waiver candidates, acquisition priority, roster fit, temporary vs. long-term value, and suggested drops.
- [ ] Opponent roster strength and plausible surge/counter scenarios.

### C. Decision-engine acceptance

- [x] Add synthetic start/sit calculation coverage for QB, RB, WR, TE, K, D/ST and FLEX, plus all supported scoring-format labels. Added in `tests/test_decision_scenarios.py`; this tests the comparison layer, not complete roster/eligibility workflows.
- [x] Add superflex eligibility rules: QB/RB/WR/TE are accepted only when provider-observed eligibility and league slot configuration allow them; K/DEF are rejected. Covered in `tests/test_roster_eligibility.py`. Full multi-slot roster-construction/optimization scenarios remain open.
- [x] Enforce server-side league/season roster membership, slot configuration and provider-observed eligibility for start/sit capture; test missing, stale, wrong-slot and cross-tenant snapshots. This is a capture-safety gate, not a full start/sit optimizer.
- [ ] Test complete start/sit recommendations using same-league scoring, role/usage, matchup, injury/availability, supporting personnel, game script and uncertainty.
- [ ] Test waiver recommendations using roster fit, acquisition likelihood, add/drop replacement value, short/long horizons and claim priority.
- [ ] Test kicker gates for weather, kicker status, quarterback/offensive-line/scoring-weapon availability and opponent context. Initial synthetic tests now prove missing weather blocks and current verified weather plus health can pass; personnel and opponent-context requirements still need end-to-end coverage.
- [ ] Test D/ST gates for opposing QB/offensive-line availability, pressure and turnover opportunity, opponent scoring environment and defensive injuries. Initial synthetic coverage confirms missing required context blocks; full D/ST matchup requirements remain open.
- [x] Test isolation of two distinct synthetic league profiles for one tenant; scoring, roster and playoff configuration hashes remain separate. This does not yet prove live Yahoo league import isolation end-to-end.
- [x] Test tenant-bound waiver add/drop proof capture, verified league-configuration hash matching, temporary/permanent intent and rejection of altered decision-key replay. This verifies capture safety, not waiver ranking/acquisition quality.
- [x] Test playoff horizon priority: a configured Week 15 bye makes Week 16 the must-win round and Week 17 conditional on advancing; the no-bye path is also covered.
- [ ] Test full waiver recommendations using roster fit, acquisition likelihood, replacement value, short/long horizons and claim priority; current coverage records a supplied recommendation but does not generate or optimize it.
- [x] Test the evidence safety gate against missing, stale, inferred, future-dated and conflicting evidence; synthetic recommendation tests also prove stale offensive availability blocks readiness. Full integration of every critical evidence gate into a live recommendation-generation pipeline remains open.
- [x] Test the explanation report's evidence/source/time, advantages, disadvantages, risks, explicit unknowns, confidence/assumption visibility and alternatives. The report summarizes supplied evidence; it does not independently fetch or validate live NFL sources.

### D. Prediction proof and self-evaluation

- [ ] Capture projections and rankings before kickoff with model version, scoring format, league/config hash, source provenance and timestamp.
- [ ] Score only against independently verified final outcomes; never use synthetic fixture outcomes as real accuracy claims.
- [ ] Report projection MAE/RMSE, ranking Spearman/top-K, start/sit counterfactual results, and waiver acquisition/add-drop value by horizon.
- [ ] Add calibration evaluation only after enough real, independently scored observations exist.
- [ ] Add regression cases for every confirmed miss so a future code change cannot silently reintroduce it.
- [ ] Keep synthetic scenario pass rates separate from real-world prediction accuracy.

## Required local checks

Run from the repository root after installing `.[dev]`:

```bash
pytest
ruff check .
ruff format --check .
pip-audit --skip-editable
alembic upgrade head
alembic current
```

The PostgreSQL acceptance job must run with a disposable PostgreSQL 16 database and execute `tests/test_postgres_immutability.py`. Do not point acceptance tests at production data.

## Yahoo-only tasks (wait for authorization)

- [ ] Confirm the registered Yahoo app, approved Fantasy Sports API permission, client credentials and exact HTTPS redirect URI.
- [ ] Perform real user consent and verify Yahoo OIDC identity binding.
- [ ] Import the user's leagues, teams, settings and roster read-only.
- [ ] Reconcile every required league-truth field; keep the profile partial until verified.
- [ ] Keep Return of the Masters and House of Pain as separate tenant-scoped league profiles.
- [ ] Verify live refresh-token rotation and provider rate/error handling.
- [ ] Do not request lineup or transaction write permissions for initial testing.

## Exit criteria before claiming D.N.A. is ready for real-world testing

1. Latest exact branch head has a complete green GitHub Actions run: Python 3.11/3.12 tests, migrations, Ruff lint/format, dependency audit, and PostgreSQL 16 job.
2. Security/tenant-isolation adversarial tests pass.
3. Synthetic scenarios cover all positions, both separate leagues, injury/transaction/usage/matchup/weather/waiver cases, and fail-closed behavior.
4. Decision recommendations are generated only from server-verified league truth, player eligibility and current evidence.
5. Prediction capture/scoring is demonstrated end-to-end with a clearly separated synthetic test report and real-data report.
6. Remaining live-provider, calibration, production-security and deployment limitations are explicitly documented.

Passing these checks is not a production deployment and does not prove real-world accuracy. No merge or deployment is authorized by this plan.


## Latest acceptance verification — 2026-12-07/08

- Current acceptance branch head verified: `bbd1e923418ddb352c31fa18a538ab82014202a7`.
- GitHub Actions run [47953802076](https://github.com/ejbm2001/Fantasy-System/actions/runs/47953802076) completed successfully on that exact commit. All four jobs passed: Python 3.11 test-and-lint, Python 3.12 test-and-lint, dependency audit, and PostgreSQL 16 migration/immutable-proof-record acceptance.
- A second workflow run [47953790118](https://github.com/ejbm2001/Fantasy-System/actions/runs/47953790118) on the same head also completed successfully.
- The earlier failed run [47952341111](https://github.com/ejbm2001/Fantasy-System/actions/runs/47952341111) tested an earlier commit and is superseded by the successful runs above. The failure was in the test job; dependency audit and PostgreSQL immutability had passed.
- Existing security regression coverage was rechecked in the current branch tree: authenticated identity cannot be replaced by a query owner ID; league reads and roster eligibility are tenant/league scoped; Yahoo token lookup/revocation is tenant scoped; duplicate connected Yahoo accounts are rejected; OAuth state is one-time, owner/provider/redirect bound and expires; Yahoo OIDC issuer, audience, expiry, nonce and signing-key failures are rejected; cross-tenant Yahoo import and waiver-outcome access are rejected.
- Superflex eligibility coverage is present: QB/RB/WR/TE can pass only with matching provider-observed eligibility and a configured league slot; K/DEF are rejected. This does not establish full multi-slot roster construction or lineup optimization.
- Remaining security work: concurrent-request/idempotency tests, PostgreSQL rollback/recovery and backup/restore tests, independent authorization/penetration review, production secret/key lifecycle controls, rate limiting and audit logging.
- Remaining football/decision work: end-to-end start/sit and waiver recommendation generation, complete kicker and D/ST personnel/opponent-context gates, broader usage/opponent-weakness synthetic fixtures, and verified live NFL feeds.
- Prediction proof remains a capture/reporting foundation: live pre-kickoff forecast collection, sufficient independently verified outcomes, calibration and demonstrated decision improvement remain open.
- No Yahoo live consent/import, merge, deployment or production data operation is claimed. Keep PR #6 in draft and do not merge or deploy without explicit authorization.



## Latest acceptance verification — 2026-12-08

- Current acceptance branch head: `8262fc2cc339e525fa52a1142107d5812fff1df2`.
- GitHub Actions run [47957693190](https://github.com/ejbm2001/Fantasy-System/actions/runs/47957693190) completed successfully on that exact commit. All four jobs passed: Python 3.11 and 3.12 test/lint/migration/format checks, dependency audit, and PostgreSQL 16 migration/immutability acceptance.
- Both Python versions reported **338 passed, 1 skipped, 5 warnings**. The skipped test is environment-gated; the PostgreSQL-specific acceptance is run separately in its dedicated job.
- New database-level regression tests directly exercise uniqueness constraints for start/sit decisions, start/sit outcomes, waiver decisions, and waiver outcomes at the same horizon. These complement service-level idempotency tests.
- New synthetic scenarios preserve a low-probability late starter-activation contingency as an explicit assumption with confidence and an alternative, and block recommendation readiness when offensive-availability evidence is stale.
- The synthetic scenario suite and evidence gate remain offline fixtures only. They are not live NFL facts, real forecast accuracy, or proof that the system independently generates all player probabilities.
- Still open: true simultaneous-request concurrency/idempotency tests; PostgreSQL transaction rollback/recovery and backup/restore acceptance; full end-to-end recommendation generation from current verified NFL sources; more complete injury/usage/opponent weakness/waiver acquisition/DST/kicker decision pipelines; pre-kickoff forecast capture and real-outcome scoring/calibration.
- Yahoo authorization and live Yahoo league import remain pending. No live provider data test, merge, deployment, or production operation is claimed. PR #6 remains open and draft.



## PostgreSQL rollback verification — 2026-12-08

- Added `test_postgres_unique_violation_rolls_back_and_connection_recovers` to `tests/test_postgres_immutability.py`.
- The test runs against the dedicated PostgreSQL 16 CI service, creates a duplicate owner/prediction-key violation, rolls back, verifies no partial row remains, and then inserts the same logical record successfully on the same connection.
- Exact branch head `d4e49ecc56e7d6bdad7aa1bd0d607bf9e26ce3bb` passed all four CI jobs in [run 47958123143](https://github.com/ejbm2001/Fantasy-System/actions/runs/47958123143). Both Python versions passed tests, migrations, Ruff lint and formatting; dependency audit and PostgreSQL acceptance passed.
- This verifies transaction rollback/recovery only. Backup/restore and concurrent-request race behavior remain open.



## Concurrent decision-capture verification — 2026-12-08

- Added savepoint-based race recovery to `record_start_sit_decision` and `record_waiver_decision`. When simultaneous requests attempt the same owner/decision key, a unique-constraint loser reloads the winning row: an identical digest returns the existing immutable record; a changed digest is rejected. The savepoint keeps the outer transaction usable.
- Added deterministic unit regressions that force the pre-read to miss an existing row, exercise the unique-constraint recovery path, return the same row for identical evidence, and reject changed evidence.
- Added true PostgreSQL 16 concurrent-session tests for both start/sit and waiver capture. Each test coordinates two independent sessions so both read before either inserts, then verifies both calls return the same decision ID and exactly one row exists.
- Latest code head `038a236dc1994dfe812f8f577158a93c9b9ddc45` passed all four CI jobs in [run 47959315366](https://github.com/ejbm2001/Fantasy-System/actions/runs/47959315366). Python 3.11 and 3.12 each report **342 passed, 4 skipped, 5 warnings**; PostgreSQL 16 reports **4 passed**; migrations, Ruff lint/format and dependency audit passed.
- Remaining concurrency gaps: player-identity crosswalk and other provider/league ingestion paths. Backup/restore remains untested. These are not being represented as complete.
- No live Yahoo authorization/import, live NFL source verification, production deployment, or real forecast accuracy is claimed. Keep PR #6 open and draft; do not merge or deploy.



## Evidence-ingestion and outcome-concurrency verification — 2026-12-08

- `store_evidence` now checks the full provider-record identity scope before insert. An identical provider record returns the existing immutable row; a changed value/state/source/payload under the same identity is rejected instead of being silently overwritten.
- Evidence ingestion uses a nested transaction/savepoint. If two requests race to insert the same provider record, the unique-constraint loser reloads and returns the matching winner without invalidating the outer transaction.
- Added unit tests for same-record replay with a later retrieval timestamp (the first stored timestamp is retained) and for rejecting changed content.
- Added PostgreSQL 16 simultaneous-session tests for duplicate evidence ingestion and waiver outcome recording. Along with existing PostgreSQL tests, the suite now covers concurrent start/sit capture, waiver capture, start/sit outcome scoring, waiver outcome recording, evidence ingestion, transaction rollback/recovery, and immutable proof triggers.
- Exact branch head `5c9c0747124844516206ff46d2585bd552cad25b` passed all four CI jobs in [run 47960837390](https://github.com/ejbm2001/Fantasy-System/actions/runs/47960837390). Python 3.11 and 3.12 each report **346 passed, 7 skipped, 5 warnings**; PostgreSQL 16 reports **7 passed**; Ruff lint/format, migrations, and dependency audit passed.
- Remaining database-operations gaps include concurrency coverage for remaining provider/league ingestion paths beyond evidence and player-identity crosswalks. PostgreSQL backup/restore validation is covered by CI, but operational backup retention, off-site storage, restore drills and recovery-time objectives remain release-operations work.
- No Yahoo live authorization/import, live NFL source verification, complete end-to-end recommendation generation, production deployment, or real forecast accuracy is claimed. PR #6 remains open and draft; do not merge or deploy.



## PostgreSQL backup/restore verification — 2026-12-08

- Added a CI recovery step using the matching `postgres:16` client tools to avoid cross-major-version restore incompatibilities.
- CI creates a custom-format dump of the PostgreSQL 16 acceptance database, creates a separate empty restore database, and restores the dump with owner/ACL exclusions.
- The restored database is checked against the source for the Alembic schema version, row counts across all six prediction/start-sit/waiver proof tables, and all six immutable-record triggers.
- Exact branch head `9601aa23cf4d215d217a181c34621ba9ba381908` passed all four jobs in [run 47961434779](https://github.com/ejbm2001/Fantasy-System/actions/runs/47961434779). Python 3.11 and 3.12 each report **346 passed, 7 skipped, 5 warnings**; PostgreSQL acceptance reports **7 passed**; backup/restore, migrations, lint/format and dependency audit all passed.
- This is a disposable-database logical backup/restore test. It does not establish production backup retention, encryption/key recovery, off-site replication, point-in-time recovery, or a tested recovery-time objective.



## Player-identity crosswalk concurrency verification — 2026-12-08

- `store_crosswalk` now uses a nested transaction/savepoint for first-time inserts. If two requests race for the same provider/player identity, the unique-constraint loser reloads the winner: the same canonical mapping returns the existing row, while a different canonical mapping is rejected as an identity collision.
- Added deterministic unit tests for identical racing mappings and conflicting racing mappings.
- Added a PostgreSQL 16 simultaneous-session test that synchronizes both sessions after their initial reads, then verifies identical crosswalk requests return the same row ID and exactly one row is stored.
- Exact branch head `158bff5ef83b8a148e18cc8fd7d80014e6383330` passed all four CI jobs in [run 47961781718](https://github.com/ejbm2001/Fantasy-System/actions/runs/47961781718). Python 3.11 and 3.12 each report **348 passed, 8 skipped, 5 warnings**; PostgreSQL acceptance reports **8 passed**; backup/restore, migrations, Ruff lint/format and dependency audit passed.
- Still open: concurrency coverage for other provider/league ingestion paths; production-grade backup retention, off-site recovery and recovery-time objectives.



## Scenario-weighted decision engine — 2026-12-08

- Added `app/services/scenario_engine.py`, a scenario-weighted start/sit analysis module. It calculates expected points for both players, expected point differential, differential standard deviation, P10/P90 downside/upside, probability each candidate outscores the other, and optional lineup-level team win/tie probability from joint team outcome scenarios.
- Every candidate requires separately sourced and timestamped player-usage evidence (snap share, route participation, target share, carries and red-zone touches), opponent weakness evidence (pressure/sacks, rush defense, TE coverage, explosive-pass and red-zone defense), and availability evidence (player status, QB, offensive line, key weapons, opponent front seven and secondary).
- The module rejects missing/mismatched candidate evidence, unverified league truth, unverified eligibility, failed safety gates, out players, stale/future-dated evidence, and scenario probabilities that do not sum to 1. Low-confidence evidence is surfaced as a warning instead of being hidden.
- Low-probability branches remain visible with their probability, conditional points and downside. The synthetic acceptance test includes a 15% late-starter/backup-workload branch and separately calculates a 65% lineup win probability from supplied team outcome scenarios.
- Exact code head `662e1f93ac2b36c0e0af29ee07f25e95b4acd46a` passed all four CI jobs in [run 47963010718](https://github.com/ejbm2001/Fantasy-System/actions/runs/47963010718). Python 3.11 and 3.12 each report **357 passed, 8 skipped, 5 warnings**; PostgreSQL acceptance reports **8 passed**; backup/restore, migrations, lint/format and dependency audit passed.
- Important limitation: this module computes from supplied joint scenarios; it does not yet generate scenario probabilities from live NFL feeds or independently derive player/team outcome distributions. It is not yet wired into the public API or D.N.A. orchestrator, and no real-world calibration is claimed. Integration and live-source validation remain open.



## Primary decision-engine integration — 2026-12-08

- Exposed the scenario-weighted analysis through `app.services.decision_engine.analyze_start_sit_scenarios`, so callers can route structured scenario inputs through the primary decision-engine service rather than importing the lower-level scenario module directly.
- Added a regression test proving the primary service wrapper returns the scenario-weighted player preference and team win probability.
- Exact code head `a1deda2258cfa0a1ecddf8749a3182e6cffd5bd5` passed all four CI jobs in [run 47963719774](https://github.com/ejbm2001/Fantasy-System/actions/runs/47963719774). Python 3.11 and 3.12 each report **358 passed, 8 skipped, 5 warnings**; PostgreSQL acceptance reports **8 passed**; backup/restore, migrations, lint/format and dependency audit passed.
- This is service-level integration only. It is not yet a public API route or an orchestrator that retrieves persisted usage/matchup/availability evidence and generates scenario probabilities. Live-source generation, API authorization/persistence, pre-kickoff ledger capture, and calibration remain open.



## Persisted usage, availability and opponent-defense evidence — 2026-12-08

- Added evidence categories and freshness limits: player usage (6 hours), availability (2 hours), and opponent defense (12 hours).
- Player ingestion now validates structured JSON into typed usage and availability evidence: snap share, route participation, target share, carries, red-zone touches, role, player status, QB availability, offensive-line availability, key weapons, opponent front seven and secondary availability.
- Added `NFLTeamClaim` and `ingest_nfl_team_claim` for team-scoped opponent-defense evidence: pressure and sack rates, rush yards allowed, TE yards per route allowed, explosive-pass rate allowed, and red-zone TD rate allowed.
- Added separate persisted player and team evidence gates. Scenario evidence loading requires enabled sources, verified claims, matching player/team identities, current timestamps, and no unresolved conflicting values.
- Added `load_candidate_evidence`, which constructs typed scenario evidence only from persisted claims; it does not accept caller-supplied metrics as verified evidence.
- Added tests for structured player/team claim normalization, evidence persistence, loading from the database, and blocking when opponent evidence is missing.
- Exact branch head `badc25c9f771427b0ee6fb984efe5783467cdbbb` passed all four CI jobs in [run 47965386623](https://github.com/ejbm2001/Fantasy-System/actions/runs/47965386623). Python 3.11 and 3.12 each report **362 passed, 8 skipped, 5 warnings**; PostgreSQL acceptance reports **8 passed**; backup/restore, migrations, lint/format and dependency audit passed.
- Remaining limitation: no live provider is yet fetching these new usage/availability/opponent metrics, and scenario probabilities are not yet generated by the full orchestrator. Synthetic evidence proves validation and persistence behavior, not real NFL data accuracy.



## Start/sit capture scenario-evidence safety gate — 2026-12-08

- The authenticated `POST /v1/decisions/start-sit` capture route now loads scenario evidence from the database for both candidates before accepting a decision.
- Each candidate must have current, verified, source-authorized player usage, availability and opponent-schedule evidence. The resolved opponent must match the persisted schedule claim, and the opponent team must have current, verified opponent-defense evidence. Existing server-verified roster eligibility and the original decision-safety gate still apply.
- Missing, stale, conflicting, inferred-only or unauthorized scenario evidence blocks capture with HTTP 409. Caller-supplied metrics are not treated as verified evidence.
- The immutable decision evidence snapshot now stores the typed usage, opponent-defense and availability evidence, including source IDs and retrieval timestamps. It explicitly records `scenario_analysis_status=evidence_ready_probability_generation_not_yet_wired`.
- Exact code head `e73216ab0b995d109c5ee905e213f69578151a39` passed all four CI jobs in [run 47966496301](https://github.com/ejbm2001/Fantasy-System/actions/runs/47966496301). Python 3.11 and 3.12 each report **364 passed, 8 skipped, 5 warnings**; PostgreSQL acceptance reports **8 passed**; backup/restore, migrations, Ruff lint/format and dependency audit passed.
- Important limitation: the capture route still receives the projected point values and recommendation from its caller. It now verifies and snapshots critical evidence, but it does not yet generate the player scenario probabilities or lineup-level win probability internally. The public recommendation/orchestration path and live provider adapters remain open.



## Mandatory kicker pre-finalization gate — 2026-12-08

- Added `app/services/kicker_gate.py` and exposed it through the primary decision engine as `evaluate_kicker_candidate`.
- The gate requires verified league truth and roster eligibility, exact stadium forecast for kickoff, current weather, kicker health/practice/game designation, QB/OL/key scoring-weapon availability, and opponent defensive context.
- Weather checks include indoor/outdoor status, sustained wind, gusts, precipitation and temperature. Kicker status, practice participation, offensive personnel and opponent defense each have explicit freshness windows; stale or future-dated evidence blocks ranking.
- Out or doubtful kickers are blocked. Questionable status, DNP/limited practice, wind/gusts, precipitation, cold, reduced QB/OL/weapons availability, opponent field-goal block rate and red-zone defense are surfaced as warnings/risk flags. Source IDs and retrieval timestamps are returned with the gate result.
- Thresholds are explicit heuristics and are labeled uncalibrated; this gate verifies evidence and surfaces risk but does not itself project kicker fantasy points.
- Exact code head `a47862ecda15278302bd94c7297e25d9daabad6a` passed all four CI jobs in [run 47967004323](https://github.com/ejbm2001/Fantasy-System/actions/runs/47967004323). Python 3.11 and 3.12 each report **381 passed, 8 skipped, 5 warnings**; PostgreSQL acceptance reports **8 passed**; backup/restore, migrations, Ruff lint/format and dependency audit passed.
- Remaining limitation: the kicker gate is service-level and not yet wired into a live kicker-ranking API/orchestrator. No live stadium-weather, injury/practice, personnel or opponent-defense provider has been connected to populate it.


## Latest verified acceptance checkpoint — 2026-12-08

- Exact tested code head before documentation refresh: `4ee856144412cb8a9d05794de3c7697ac8ad01ee`.
- GitHub Actions run [47967173500](https://github.com/ejbm2001/Fantasy-System/actions/runs/47967173500) passed on that exact head: 381 passed and 8 skipped on Python 3.11; 381 passed and 8 skipped on Python 3.12. Ruff lint/format passed and dependency audit found no known vulnerabilities.
- PostgreSQL 16 acceptance job passed 8 tests, including migrations through revision `0010_league_roster_eligibility`, immutable proof-trigger verification and backup/restore parity for migration version, six proof-table row counts and six immutable triggers.
- The run verifies the branch's code and CI workflow; it does not certify live Yahoo access, live NFL evidence, complete recommendation generation, production security, deployment or real-world prediction accuracy.
- The local test procedure is now documented in [pre-yahoo-test-runbook.md](pre-yahoo-test-runbook.md).

### Current test-start boundary

**Ready now:** run the automated acceptance suite locally; exercise synthetic fixtures and regression tests; test the local API health and inspect its OpenAPI contract; continue offline security, league-isolation, evidence-gate and persistence testing.

**Not yet ready:** treat the system as a live fantasy decision product or use it to make real Yahoo league recommendations. Yahoo profiles remain partial until live settings are reconciled; live NFL/provider feeds are not activated; the start/sit and waiver endpoints capture proof of supplied proposals rather than independently generating complete optimized recommendations; D/ST and full all-position pipelines still need end-to-end completion; real outcomes and calibration require independently verified game results.

Do not remove these boundaries merely because CI is green. Keep PR #6 in draft and do not merge or deploy.
