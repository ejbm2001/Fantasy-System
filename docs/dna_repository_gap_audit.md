# D.N.A. Repository Gap Audit

**Audit date:** 2026-12-22  
**Repository:** ejbm2001/Fantasy-System  
**Audited branch:** dna/supporting-cast-impact-engine  
**Scope:** Compare documented D.N.A. product requirements and prior design decisions with files visible in the repository tree. This is a repository-presence audit, not proof that absent functionality exists nowhere in an external service.

## Executive finding

The repository is an early backend foundation, not yet the complete D.N.A. decision product. The visible tree contains a small number of Python files. The application entry point imports multiple packages and modules that are not present in the inspected tree; this is a blocking structural gap that must be reconciled before claiming the service starts or its full suite runs.

## Present in the inspected tree

- FastAPI application entry point with health, Yahoo OAuth, and SportsDataIO operations routes.
- SportsDataIO NFL evidence ingestion adapter with explicit provider-player crosswalk requirements and source-registry gates.
- SportsDataIO ingestion tests.
- Supporting Cast Impact & Dependency Engine isolated utility, tests, and design documentation on this development branch.

Presence in a file does not prove runtime integration, provider entitlement, or production operation.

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
- League Truth Lock that blocks advice when identity, scoring, roster, opponent, or availability evidence is missing or stale.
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
- CI workflow, dependency manifests, reproducible local test instructions and test artifacts.
- Integration resilience, provider rate-limit/retry/partial-failure controls and operational monitoring.
- Controlled release gates, deployment/rollback evidence and production health monitoring.
- Internationalization/review translation and product compliance firewall.

## Immediate repository blockers

1. Reconcile the imports in `app/main.py` with the actual tracked source tree. The inspected tree does not include many imported modules/packages.
2. Locate or restore dependency manifests and documented Python/runtime versions.
3. Establish a reproducible test command and CI workflow; do not report tests as passed until an actual run result is captured.
4. Run the entire existing test suite, not just the newly added module tests.
5. Confirm the development branch contains all expected files and that no work was written to `main`.

## Recommended build order

1. **Repository integrity and reproducible test baseline:** restore missing modules/manifests or correct imports; run baseline tests and CI.
2. **League Truth Lock:** enforce verified league/team/scoring/roster/opponent context and fail closed on missing or stale evidence.
3. **Evidence and identity graph:** canonical player/team identities, crosswalk coverage, source provenance, freshness, conflicts and account isolation.
4. **Supporting-cast and injury domino graph:** add real usage-derived edges and role-specific impact; keep point adjustments disabled until calibrated.
5. **Decision engine integration:** scenario distributions, counterfactuals, matchup win probability and Decision Value.
6. **Transactions and waiver intelligence:** opportunity, urgency, replacement, opponent blocking and roster constraints.
7. **Prediction Ledger and calibration:** lock forecasts, record outcomes, test calibration, detect regressions.
8. **Advanced intelligence:** market, game-script, coaching, incentives, eliminated-team rookies, weather, division and schedule modules.
9. **Security/acceptance/release:** full tenant isolation, resilience, monitoring, controlled release and production verification.

## Status vocabulary

- **Designed:** requirement documented; no code evidence yet.
- **Implemented, isolated:** code exists but is not connected to decision flow.
- **Integrated:** called by the application with verified input contracts.
- **Tested:** an actual test run completed and its result is retained.
- **Production verified:** deployed and observed with real provider data and operational checks.

Never upgrade a status based on documentation or generated code alone.
