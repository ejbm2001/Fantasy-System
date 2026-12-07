# D.N.A. Pre-Yahoo Test Readiness Plan

Last reviewed: 2026-12-07

## Purpose

Complete and verify as much of D.N.A. as possible without Yahoo developer approval. Yahoo approval is required only for real Yahoo consent, authenticated account identity, and live league/settings/roster synchronization. It is not required to test the decision engine, evidence rules, league configuration model, prediction ledger, simulated football scenarios, or most security and regression behavior.

## Current repository baseline

- Repository: `ejbm2001/Fantasy-System`
- Working branch: `acceptance/phase-0-audit-2026-12-07`
- Work remains on development/acceptance branches. Do not merge or deploy without explicit authorization.
- Last fully green acceptance baseline: commit `341fb64ec21bde9e99b6966a0cd41411b6fcb1d4`, GitHub Actions run [47866478758](https://github.com/ejbm2001/Fantasy-System/actions/runs/47866478758): 185 tests passed on Python 3.11 and 3.12; migrations, Ruff, dependency audit and a separate PostgreSQL 16 immutability job passed.
- A later Yahoo endpoint run [47872598939](https://github.com/ejbm2001/Fantasy-System/actions/runs/47872598939) ran tests and migrations successfully on both Python versions, and its PostgreSQL and dependency-audit jobs passed, but both Python jobs failed Ruff lint. The formatting correction commit `ebec429e74dd2cfc1048c0bf95bfe41d4d809bc1` then had workflow run [47872822884](https://github.com/ejbm2001/Fantasy-System/actions/runs/47872822884) cancelled. Therefore the newest Yahoo integration changes are NOT yet fully CI-verified. Rerun the complete workflow on the latest branch head before treating it as green.
- New synthetic cross-position scenario tests were added in `tests/test_decision_scenarios.py` and are included in the current branch head. They cover QB/RB/WR/TE/K/DST/FLEX comparison outputs, supported scoring labels, correlation effects on uncertainty, and fail-closed missing-weather / missing-context gates. The latest CI run confirms the test suite passes on Python 3.11 and 3.12.
- Yahoo OAuth authorization-code flow, one-time state, PKCE, OIDC ID-token validation, encrypted token storage, refresh-token rotation, logged-in-user league/team discovery, and authenticated league import are implemented with fixture tests. No real Yahoo app authorization or live Yahoo account import has been performed. Imported league profiles remain partial until authoritative settings are reconciled.


- Latest branch head at review: `5bc33a062e3c1548912878a4dbacda819ffd8bd`. GitHub Actions runs [47906602248](https://github.com/ejbm2001/Fantasy-System/actions/runs/47906602248) and [47906586227](https://github.com/ejbm2001/Fantasy-System/actions/runs/47906586227) both completed with the same result: all tests passed on Python 3.11 and 3.12; migrations passed; Ruff lint passed; dependency audit passed; PostgreSQL 16 immutability job passed. Both Python jobs failed only at `ruff format --check`, which reported 13 unformatted files (4 application files and 9 test files). Thus this head is NOT fully green. Formatting must be corrected and the complete workflow rerun. The duplicate run does not count as independent verification.

## Work that can be completed without Yahoo

### A. Security and tenant isolation

- [ ] Build adversarial tests for cross-user league reads/writes, cross-league roster access, token ownership, forged owner IDs, duplicate provider accounts, replayed OAuth state, expired state, and cross-tenant decision/outcome writes.
- [ ] Verify every API route derives owner identity from authenticated claims; no caller-supplied owner identifier may authorize access.
- [ ] Add concurrent request tests for duplicate ingestion, idempotency, decision capture, and outcome scoring.
- [ ] Add PostgreSQL rollback/recovery and backup/restore acceptance. Current PostgreSQL CI proves migrations and immutability triggers only; it does not prove concurrency, backup/restore, or production operations.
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
- [ ] Add full superflex eligibility, roster-construction and waiver add/drop scenario tests; the cross-position comparison test does not prove those workflows.
- [ ] Test start/sit decisions using same-league scoring, verified eligibility, role/usage, matchup, injury/availability, supporting personnel, game script and uncertainty.
- [ ] Test waiver recommendations using roster fit, acquisition likelihood, add/drop replacement value, short/long horizons and claim priority.
- [ ] Test kicker gates for weather, kicker status, quarterback/offensive-line/scoring-weapon availability and opponent context. Initial synthetic tests now prove missing weather blocks and current verified weather plus health can pass; personnel and opponent-context requirements still need end-to-end coverage.
- [ ] Test D/ST gates for opposing QB/offensive-line availability, pressure and turnover opportunity, opponent scoring environment and defensive injuries. Initial synthetic coverage confirms missing required context blocks; full D/ST matchup requirements remain open.
- [ ] Test league separation with two independent league profiles; settings, rosters, waiver priority and proof records must never cross.
- [ ] Verify missing, stale, inferred or conflicting critical evidence blocks a recommendation instead of silently filling gaps.
- [ ] Ensure every recommendation explanation records evidence/source/time, advantages, disadvantages, risks, uncertainty, and alternatives.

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
