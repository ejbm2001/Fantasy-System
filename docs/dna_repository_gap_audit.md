# D.N.A. Repository Gap Audit

**Audit date:** 2026-12-22  
**Repository:** ejbm2001/Fantasy-System  
**Audited branch:** dna/supporting-cast-impact-engine  
**Scope:** Compare documented D.N.A. product requirements and prior design decisions with files visible in the repository tree. This is a repository-presence audit, not proof that absent functionality exists nowhere in an external service.

## Executive finding

The repository is an early backend foundation, not yet the complete D.N.A. decision product. Both `main` and the development branch contain the same incomplete application tree. `app/main.py` imports numerous core, database, schema, authentication, Yahoo, and decision-engine modules that are not tracked in either branch. The initial commit tree contained only `README.md`, and the checked Git history did not reveal earlier versions of the missing modules to restore. This is a blocking structural gap, not a missing dependency that can be repaired by installing packages.

## Present in the inspected development tree

- FastAPI application entry point with health, Yahoo OAuth, and SportsDataIO operations routes.
- SportsDataIO NFL evidence ingestion adapter with explicit provider-player crosswalk requirements and source-registry gates.
- SportsDataIO ingestion tests.
- Supporting Cast Impact & Dependency Engine isolated utility, tests, and design documentation.
- Provider-agnostic League Truth Lock utility, tests, and integration contract documentation.
- GitHub Actions workflow covering both isolated safety test modules.

Presence in a file does not prove runtime integration, provider entitlement, or production operation. The isolated safety workflow completed successfully on 2026-12-22 for commit `9bfea34c5568d5d91b2de30d132ef9691b36eb68`; both test files passed. This does not validate application startup or Yahoo integration.

## Structural blockers confirmed

1. The tracked tree has no `app/core`, `app/db`, or `app/schemas` packages despite imports from those packages in `app/main.py`.
2. The tree has no majority of the service modules imported by `app/main.py`; only `sportsdataio_ingestion.py` and the isolated supporting-cast module are present under `app/services`.
3. The ingestion test refers to `tests/fixtures/sportsdataio/2026REG-week14`, but that fixture directory and its JSON files are absent from the inspected tree.
4. No Python dependency manifest, lockfile, or documented supported runtime is present.
5. No historical copy of the missing application modules was found in the initial commit or path-specific commit history checks.
6. The CI workflow is intentionally scoped to the two isolated safety modules. It does not claim the application or ingestion suite is runnable.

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
| Supporting Cast tests | Tested; included in passing isolated CI run |
| League Truth Lock utility | Implemented, isolated; 16 targeted test cases included in passing CI run |
| Isolated safety CI | Passed; run 51067723323, both test files successful |
| League Truth Lock route integration | Not integrated; application foundation missing |
| SportsDataIO ingestion | Source and tests present; required fixtures and imported dependencies absent |
| FastAPI application startup | Blocked by missing tracked modules |
| Yahoo OAuth/live provider integration | Not verified; external Yahoo approval remains a blocker |
| Multi-league League Truth Lock | Standalone gate implemented; provider retrieval, tenant authorization, and route integration remain open |
| Merge/deployment | Not performed |

## Recommended build order

1. **Recover or reconstruct the missing application foundation:** restore core/database/schema/service modules from an authoritative source or rebuild them with tests; do not create placeholder imports.
2. **Restore dependency and fixture reproducibility:** pin supported Python/dependencies and restore sanitized fixture data with provenance.
3. **Establish a full CI baseline:** run all unit/integration tests and application import/startup checks; preserve actual results.
4. **League Truth Lock integration:** connect the standalone gate to authenticated routes after the application foundation is restored.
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
