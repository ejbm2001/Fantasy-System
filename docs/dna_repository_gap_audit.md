# D.N.A. Repository Gap Audit

**Audit date:** 2026-12-22  
**Repository:** ejbm2001/Fantasy-System  
**Audited branch:** dna/supporting-cast-impact-engine  
**Scope:** Compare documented D.N.A. product requirements and prior design decisions with files visible in the repository tree. This is a repository-presence audit, not proof that absent functionality exists nowhere in an external service.

## Executive finding

The repository is an early backend foundation, not yet the complete D.N.A. decision product. Both `main` and the development branch contain the same incomplete application tree. `app/main.py` imports numerous core, database, schema, authentication, Yahoo, and decision-engine modules that are not tracked in either branch. The initial commit tree contained only `README.md`, and the checked Git history did not reveal earlier versions of the missing modules to restore. This is a blocking structural gap, not a missing dependency that can be repaired by installing packages.

## Present in the inspected development tree

- Existing FastAPI entry point and route definitions (not importable yet because many referenced modules remain absent).
- Reconstructed Python package layout, validated settings, SQLAlchemy declarative base, SQLite-compatible engine/session factory, and core NFL evidence tables.
- SportsDataIO NFL evidence ingestion adapter with explicit provider-player crosswalk requirements and source-registry gates.
- Reconstructed evidence category/state/hash contracts and normalized NFL claim persistence with conflict recording.
- Sanitized deterministic replay fixtures for the 2026REG Week 14 feed.
- Shared scoring-format enum and strict persisted projection evidence loader.
- Supporting Cast Impact & Dependency Engine and provider-agnostic League Truth Lock, each with unit tests and design documentation.
- `pyproject.toml` with Python 3.12+ runtime and core/test dependencies.
- GitHub Actions workflow running the Supporting Cast, League Truth Lock, and SportsDataIO ingestion test files.

Presence in a file does not prove production integration or provider entitlement. The workflow completed successfully on commit `30a6c5b99e5a96f30d1ad3b9db18ddf9c40451a8` with **40 passed**. This validates these test suites only; it does not validate the full FastAPI application or Yahoo integration.

## Structural blockers confirmed

1. The core `app/core`, `app/db`, and package initializers have now been reconstructed, but the database model set is only sufficient for the current evidence-ingestion tests.
2. The majority of service modules imported by `app/main.py` remain absent, including authentication, Yahoo OAuth/import, prediction ledger, scenario and decision services, and most schemas/models. The full FastAPI app still cannot import.
3. Sanitized replay fixtures for `tests/fixtures/sportsdataio/2026REG-week14` have now been restored.
4. A `pyproject.toml` now declares the supported Python runtime and core/test dependencies; dependency lockfile and reproducible deployment image remain open.
5. No historical copy of the missing application modules was found in the initial commit or path-specific commit history checks.
6. The CI workflow now runs 36 safety and ingestion tests. The run on commit `30a6c5b99e5a96f30d1ad3b9db18ddf9c40451a8` reported `36 passed`; this still does not validate full FastAPI startup or Yahoo integration.

## Designed but not yet evidenced as implemented in this repository

### Core decision intelligence
- D.N.A. Orchestrator and evidence-weighted ensemble across independent model inputs.
- Matchup-specific win-probability engine and Decision Value optimization.
- Counterfactual lineup/add-drop/trade analysis with alternative scenarios.
- Opponent-aware decision engine and opponent roster/transaction monitoring.
- User-selectable conservative, balanced, and aggressive strategies; explicit overrides.
- FLEX preservation and authorized roster-slot optimization.
- Confidence calibration and uncertainty decomposition across recommendations.

### League truth and Yahoo integration
- Fully verified multi-league isolation for Return of the Masters and House of Pain.
- Complete Yahoo league/team/roster/settings/transactions synchronization and freshness checks.
- End-to-end OAuth lifecycle validation against a real approved Yahoo application.
- League Truth Lock integration into the application decision routes; a standalone fail-closed gate now exists, but callers do not yet invoke it.
- League-specific scoring and eligibility integration across every decision endpoint.

### Player, team, and game intelligence
- Supporting-cast dependency graph with real role/usage-derived relationships.
- Position-specific teammate impact models for QB, RB, WR, TE, K, and DEF.
- Offensive-line continuity, pass protection, pressure, rushing-lane and replacement effects.
- Routes, targets, target share, snap share, carries, red-zone usage, separation, YAC and workload trends.
- Coaching/play-caller/scheme changes and player-role change detection.
- Injury domino cascades and automatic scenario re-evaluation.
- Defensive matchup weakness, game-script, weather, fatigue, travel and schedule effects.
- Vegas totals/spreads/props and market movement, including handle-versus-ticket splits.
- Division-specific matchup analysis.
- Kicker weather and stadium/roof gate.
- Player incentives, contract status, motivation, veteran shutdown and eliminated-team rookie opportunity tracking.
- Preseason storyline tracking and hype-versus-reality/source reliability scoring.

### Waivers, roster moves, and transactions
- Transaction Intent & Opportunity gate.
- Weekly top-five waiver priorities by position with available-pool verification.
- Temporary versus long-term pickup classification and explicit drop-candidate analysis.
- Opponent-aware blocking adds and playoff schedule/urgency analysis.
- Monitoring rival teams' adds, drops, injuries and roster changes.

### Prediction proof and learning
- Prediction Ledger covering lineup, waiver, trade and matchup decisions.
- Pre-game locked game-script probabilities and post-game script-breaker analysis.
- Champion/challenger model evaluation.
- Projection, ranking, start/sit, waiver and win-probability calibration reports.
- Public correction/miss ledger and source reliability tracking.
- Adaptive learning loop with reproducible training/evaluation splits and regression protection.

### Product, security, operations and release
- Full D.N.A. UI/navigation and premium mobile experience.
- Tenant/account isolation acceptance tests and comprehensive authorization tests.
- End-to-end security, privacy, data-integrity and failure-recovery suite.
- Full application CI, dependency manifests, reproducible local test instructions and test artifacts.
- Integration resilience, provider rate-limit/retry/partial-failure controls and operational monitoring.
- Controlled release gates, deployment/rollback evidence and production health monitoring.
- Internationalization/review translation and product compliance firewall.

## Current work status

| Work item | Status |
|---|---|
| Supporting Cast calculator | Implemented, isolated |
| League Truth Lock utility | Implemented, isolated; 16 test cases pass |
| Database/evidence ingestion foundation | Implemented for the tested evidence-ingestion path |
| Sanitized SportsDataIO replay | Restored and tested |
| Verified projection loader | Implemented, isolated; ingestion-to-loader test passes |
| Combined safety + ingestion CI | Passed; 40 tests on commit `30a6c5b99e5a96f30d1ad3b9db18ddf9c40451a8` |
| Full FastAPI application startup | Still blocked by missing services, schemas, and models imported by `app/main.py` |
| League Truth Lock route integration | Not integrated; route layer is not importable |
| Yahoo OAuth/live provider integration | Not verified; external Yahoo approval remains a blocker |
| Multi-league tenant authorization | Not implemented/verified in reconstructed foundation |
| Merge/deployment | Not performed |

## Recommended build order

1. **Complete the application foundation:** reconstruct the remaining service modules, schemas, and database tables referenced by `app/main.py`; do not add placeholder imports.
2. **Finish reproducibility:** add a dependency lockfile and documented local setup; the Python 3.12 manifest and sanitized fixture replay are in place.
3. **Restore full CI coverage:** add application import/startup, API contract, and tenant-isolation tests after missing modules are reconstructed.
4. **League Truth Lock integration:** connect the standalone gate to authenticated routes and prove league/team/account scoping.
5. **Evidence and identity graph:** canonical player/team identities, crosswalk coverage, source provenance, freshness, conflicts and account isolation.
6. **Supporting-cast and injury domino graph:** add real usage-derived edges and role-specific impact; keep point adjustments disabled until calibrated.
7. **Decision engine integration:** scenario distributions, counterfactuals, matchup win probability and Decision Value.
8. **Transactions and waiver intelligence:** opportunity, urgency, replacement, opponent blocking and roster constraints.
9. **Prediction Ledger and calibration:** lock forecasts, record outcomes, test calibration, detect regressions.
10. **Advanced intelligence:** market, game-script, coaching, incentives, eliminated-team rookies, weather, division and schedule modules.
11. **Security/acceptance/release:** full tenant isolation, resilience, monitoring, controlled release and production verification.

## Status vocabulary

- **Designed:** requirement documented; no code evidence yet.
- **Implemented, isolated:** code exists but is not connected to decision flow.
- **Integrated:** called by the application with verified input contracts.
- **Tested:** an actual test run completed and its result is retained.
- **Production verified:** deployed and observed with real provider data and operational checks.

Never upgrade a status based on documentation or generated code alone.
