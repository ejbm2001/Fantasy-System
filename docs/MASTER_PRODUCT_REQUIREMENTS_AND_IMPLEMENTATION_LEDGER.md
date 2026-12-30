# D.N.A. Master Product Requirements & Implementation Ledger

**Canonical product:** D.N.A. — Decision Network Advantage  
**Repository:** `ejbm2001/Fantasy-System`  
**Reconciliation branch:** `main` (PR #43 merged 2026-12-30; merge commit `45c668ca44444405a334feabf804780a5147dbd6`)  
**Created:** 2026-12-24  
**Purpose:** One traceable inventory of every product requirement, intelligence idea, safety rule, integration, and acceptance obligation discussed for D.N.A. This ledger prevents parallel branches and old design notes from silently dropping requirements.

## 1. Non-negotiable product objective

Optimize **matchup-specific fantasy win probability and decision value**, not raw projected points. Every consequential recommendation must be league-specific, opponent-aware, evidence-backed, explainable, uncertainty-aware, reversible by the user, and recorded before outcomes for later evaluation.

Product aspiration: premium subscription product, with a long-term target of 50,000 subscribers. This is a product goal, not a current user/revenue claim.

## 2. Engineering truth labels

Every capability must be tracked separately as:
- **Specified** — documented requirement only.
- **Implemented** — code exists on a named branch/commit.
- **Unit/CI verified** — exact tests passed on the exact commit.
- **Provider verified** — live external source/account behavior actually tested.
- **Production operated** — deployed and observed in production.

A capability is not complete because it appears in a roadmap, branch name, PR title, or passing unrelated test. Synthetic fixtures are not live data. A successful CI run is not proof of calibrated fantasy accuracy or production readiness.

## 3. Master capability inventory

### A. League truth, identity, and account isolation
- Yahoo Fantasy integration: OAuth authorization, PKCE/OIDC validation, secure token vault/refresh rotation, account/team/league discovery, league settings and roster import, read-only roster and waiver-pool snapshots, schedule and scoring validation, attribution and link-back requirements.
- Keep every league, team, roster, scoring format, waiver pool, standings table, transaction stream, and decision ledger strictly isolated.
- ESPN and Sleeper provider adapters and permission-aware imports.
- Canonical player identity across NFL providers and fantasy platforms; stable provider crosswalks; team/position changes; duplicate and ambiguous identity handling.
- League Truth Lock: exact league + team + season/week + roster + opponent + scoring + roster slots + playoff format + transaction rules + freshness. Never substitute one league or team for another.
- Verified / inferred / unknown labeling; source provenance, retrieval timestamp, validity window, freshness and conflict detection.
- Missing, stale, conflicting, partial, or mismatched critical league/player data must block consequential advice.
- Yahoo product attribution and branding requirements must be respected. No unauthorized write operations.

### B. NFL evidence and source intelligence
- Provider-neutral ingestion contracts, source registry, feed health, source reliability scorecards, retries/backoff, idempotency, deduplication, freshness windows, schema drift detection, audit logs and alerting.
- Injury/practice/designation/inactive reports, depth charts, transactions, player/team status, coaching quotes, coordinator/play-calling changes and personnel decisions.
- NFL-wide 32-team preseason storyline and team-dominance tracker with point-in-time snapshots and later outcome adjudication.
- Hype-versus-reality intelligence: analyst/media/public claims, source reliability, claim direction/confidence, timestamps, track record and correction history. Do not treat popularity as truth.
- Contract/incentive intelligence: new deals, extensions, guarantees, restructures, contract-year status, holdouts, incentive thresholds, end-season shutdown/rest risk and historical backfill. Separate confirmed terms from reports and hypotheses; never infer causality from a signing.
- Historical NFL data warehouse for games, player usage, contracts, results, events and point-in-time evidence.
- Licensed/authorized source policy; no assumed access to paid feeds.

### C. Player opportunity, usage, and cascade intelligence
- Snaps, snap share, routes, route participation, targets, target share, carries, touch share, red-zone and goal-line work, third-down/two-minute usage, personnel packages, depth-chart role and workload trends.
- Separate volume from efficiency; minimum sample sizes; role and identity validation; avoid small-sample overreaction.
- Hidden usage and coaching-trust changes; breakouts and early-warning convergence; underperformance and declining-role detection.
- Injury domino effects: direct replacement, teammate/position-group, offensive line, QB, receiver/TE, defensive front/coverage, opposing offense and pace/play-selection cascades.
- Returning-player impact, reintegration/workload restrictions and displaced replacement players.
- Rookie opportunity and eliminated-team high-rated rookie usage signals.
- Fatigue/decline indicators based on workload, efficiency, availability and reliable explosiveness proxies; never diagnose a medical condition from performance.
- Coaching/scheme fit, organizational shocks and coordinator/head-coach changes.
- Workload readiness distinct from probability of playing; medical clearance and explicit unknowns remain hard gates.

### D. Matchup, environment, and game-script intelligence
- Position-specific opponent defensive vulnerability: run/pass efficiency, pressure, coverage, personnel, front, red-zone defense, injuries and scheme.
- Pregame game-script forecasts with probabilities; pass/rush rate, pace, play volume, scoring and player-role implications.
- Lock forecasts before kickoff; after game, identify script-breakers and why the forecast missed. Scripts are hypotheses, never certainty.
- Vegas spreads, totals, team totals, line movement, player props where lawfully available, handle-vs-ticket splits, underdog points and reverse-line movement. Markets are supplemental evidence and cannot override league/player truth.
- Stadium/roof, weather, sustained wind, gusts, precipitation, temperature, field/venue, travel, rest and schedule.
- Division-specific matchup patterns, home/away distinctions and opponent-specific tendencies; no blanket division rules.
- Playoff-week and remaining-schedule advantage using the user's actual league calendar and roster settings.
- Supporting-cast availability: QB, offensive line, receivers, tight ends, defensive front, corners and safeties.

### E. Decision and roster optimization
- D.N.A. Orchestrator, evidence-weighted ensemble, decision optimization, win-probability engine and Decision Value calculation.
- Start/sit and FLEX: compare all eligible roster players, user overrides, lineup slots, eligibility, game status, lock times and matchup context.
- Preserve flexibility where valuable; evaluate W/R/T options and authorized positional overrides; never sacrifice a locked or played player.
- Waiver optimizer: Tuesday-before-games top five priority adds by position from the actual available pool, projected points/ranges, short/long-term value, role, injury domino, schedule, acquisition odds and drop cost; recheck alerts as news changes.
- Transaction Intent & Opportunity gate: team urgency, final roster moves, injuries/inactives, depth-chart changes, returning players, underperforming starters, workload/goal-line role, offensive line, matchup and playoff timing.
- Opponent transaction intelligence: inspect other teams' adds/drops and roster needs; forecast likely waiver demand where evidence permits.
- Strategic blocking/game theory: block only when opponent harm outweighs user's quantified roster cost; explain the cost and no-block alternative.
- Add/drop decisions include temporary vs permanent intent, roster slot/bench/IR constraints, replacement value, opportunity cost and future-week needs.
- Trade analyzer: league settings, roster fit, schedule, positional scarcity, player value ranges, counterfactuals and opponent benefit.
- Playoff strategy: seed, bye, reseeding, elimination, must-win urgency, Week 16/17 leverage and future-week roster preservation.
- Dedicated kicker weather gate, D/ST matchup/streaming gate, TE-day hypothesis testing, position-specific safeguards.
- Explain pros, cons, risks, uncertainty, alternatives, timing/deadline and what would change the recommendation.
- Never execute a roster transaction or lineup change without explicit authorization.

### F. Prediction proof, learning, and calibration
- Immutable Prediction Ledger with timestamp, pregame lock, player/team/league identity, source snapshots, evidence IDs, model/version, confidence, probability/range, alternatives and rationale.
- Record forecasts before kickoff and preserve corrections/edits as append-only history.
- Outcome adjudication using authoritative final results and correction/finality policies.
- Calibration by decision type, position, confidence band, scoring format, sample size and time period; reliability diagrams/Brier/log loss where appropriate, MAE/RMSE and rank metrics.
- Counterfactual decision regret: compare selected action against realistic alternatives and no-action.
- Champion/challenger models; out-of-sample and leakage-resistant evaluation; drift detection and documented model changes.
- Track D.N.A. vs Yahoo, FantasyPros, RotoWire and other available baselines on identical league scoring, player pools and cutoff times. Do not claim superiority without matched samples and uncertainty intervals.
- Publicly auditable corrections/misses and source/analyst scorecards.

### G. Product experience and commercial requirements
- Core areas: Today's Edge, Find My Edge, Optimize My Team.
- Navigation concept: Home, My Team, Rankings, Projections, Waivers, Trade Analyzer, Tools, More.
- Premium dark app UX, mobile-first/iPhone support, multilingual interface and translated review/context support.
- Edge Cards, Team Audit, Edge Check, Second Opinion, “Give Me My Edge”, Prediction Ledger and accuracy reports.
- Confidence and proof shown alongside recommendations; clear user overrides and explanations.
- Alerts for injuries, inactives, usage/role shifts, waivers, weather, market changes and decision invalidation; background monitoring only when a configured refresh service actually runs.
- Security, privacy, tenant isolation, data minimization, auditability, accessibility, compliance and platform attribution.
- Subscription/business model and 50,000-subscriber aspiration; no unsubstantiated marketing or accuracy claims.

### H. Reliability, security, and controlled delivery
- Data Integrity Firewall; League Truth Lock; Decision Safety Gate; Continuous Regression Lab; Integration Resilience; Prediction Proof/Calibration; Autonomous Remediation; Controlled Release/Monitoring.
- Tenant/account isolation, authorization checks, secure OAuth/token storage, secret hygiene, encryption, audit logging and dependency/security scanning.
- CI: supported Python versions, unit/integration tests, lint/format, migrations, PostgreSQL integrity/immutability, dependency audit, API smoke and provider smoke tests.
- Provider outages, rate limits, stale feeds, partial responses, schema changes and retry behavior must fail safely.
- Autonomous remediation may open diagnostics/fixes/PRs, but must not merge/deploy or mutate user rosters without explicit authorization.
- No merge, production release, deployment, credential rotation or irreversible external action without explicit user approval.

## 4. Known design hypotheses requiring empirical validation
- Contract signing/financial commitment may correlate with role security or production; do not apply a boost without evidence and backtesting.
- TE Day and other position-day hypotheses must be tested, not assumed.
- Division split tendencies must be measured by matchup, coach, roster, venue and sample size.
- Media hype and public betting sentiment may be contrarian or predictive only for specific sources/conditions; learn source-specific reliability.
- Pregame scripts should be broken by evidence when game state diverges.
- Competitive urgency may influence team/player deployment, but must never override medical non-clearance or workload unknowns.
- Kicker weather and D/ST matchup models must be position-specific and tested.
- Opponent blocking and transaction urgency must maximize user's expected decision value, not merely prevent an opponent pickup.

## 5. Repository branch reconciliation snapshot (2026-12-24)

The repository has multiple open draft PRs and non-linear branch histories. They must not be treated as one completed product.

- `integration/phase0-intelligence-reconciliation-2026-12-17` contains the app/API acceptance foundation and a substantial DNA intelligence package.
- `feature/hype-source-intelligence` is a descendant of that integration line and contains additional app services, source/hype intelligence, preseason storyline intelligence, player identity, Yahoo, prediction, waiver, and testing work.
- PR chain #11–#17 adds player identity, Yahoo live snapshot bridge, sportsbook market intelligence/hardening, point-in-time evidence, NFL storyline dominance and immutable team-storyline snapshots. These branches are related but not all on the same exact head.
- PR #14 (point-in-time evidence) and the league-truth gate branch contain critical safety code that must be reconciled, not omitted.
- `dna/anticipatory-intelligence-engine` and PR #23 contain a separate provider-neutral ingestion/usage/weather/market/contract/standings and competitive-urgency/injury-decision package. This branch is divergent from the app/API integration lineage and must be reconciled selectively with explicit duplicate/API review.
- `feature/comprehensive-football-intelligence` contains additional opportunity, opponent counter, strategic roster, warehouse, coaching-change and cascade modules; it must be compared against the app-based lineage for unique code before integration.
- The main/default branch is not the current integration target. Do not merge these changes directly into `main`.

## 6. Reconciliation and delivery sequence

1. **Inventory freeze:** enumerate every branch, PR, module, spec, test, migration and workflow; map requirements to implementation evidence and identify duplicates/conflicts.
2. **Choose one integration spine:** use the app/API acceptance foundation plus the latest compatible identity/Yahoo/market/storyline branch as the consolidation base; do not use the divergent DNA-only branch as the application base.
3. **Safety merge:** reconcile point-in-time evidence, league truth, decision gates, player identity, tenant isolation and injury/workload gates before recommendation logic.
4. **Intelligence merge:** consolidate NFL ingestion, event/contract/coaching/hype/storyline, usage/cascade, matchup/defensive weakness, market/weather/game-script, opponent transaction and strategic roster engines.
5. **Decision flow:** connect evidence modules to one orchestrator and start/sit, waiver, trade, playoff and matchup win-probability services. A module not called by the real decision path is not operationally integrated.
6. **Proof loop:** lock predictions, ingest final results, score outcomes, backtest and calibrate; preserve champion/challenger and counterfactual analysis.
7. **Provider validation:** run no-cost/public-feed tests first; then Yahoo authenticated read-only tests when approval, token and consent exist; never claim Yahoo live tests before they run.
8. **Product/operations:** complete UX/API surfaces, alerts, monitoring, security, mobile/multilingual support, and release gates.
9. **Acceptance:** run full tests, exact-commit CI, migration/DB checks, provider smoke checks, two-league isolation scenarios, decision scenarios and offline live-test checklist. Report gaps honestly.

## 7. Required acceptance scenario matrix

At minimum, test:
- Two Yahoo leagues with different settings and teams never cross-contaminate.
- Wrong player/team/provider identity, duplicate IDs, trades/team changes and ambiguous players fail closed.
- Stale/conflicting injury, coach, standings, usage, weather, market and roster evidence.
- Medical non-clearance, unknown workload, inactive, played, bye, locked and ineligible players.
- QB/RB/WR/TE/K/DST/FLEX decisions under multiple scoring/roster formats.
- Injury domino, teammate return, offensive-line/QB change, role loss, rookie opportunity and coaching change.
- Pregame forecast lock, late information cutoff, script-breaker and outcome adjudication.
- Market movement, handle/ticket divergence and source absence.
- Waiver pool completeness, add/drop cost, opponent blocking, transaction limits, FAAB/priority and future-week preservation.
- Playoff byes, reseeding, must-win urgency, eliminated teams and Week 16/17 roster choices.
- Kicker weather, D/ST matchup, TE hypotheses, travel/rest and division/home-away patterns.
- Yahoo disconnect, OAuth expiry/refresh, account recovery, read-only permissions and missing attribution.
- Prediction correction, calibration sample insufficiency, model drift and no leakage.
- Provider outage/rate limit/schema drift; autonomous remediation never bypasses approval.

## 8. Current known external blockers (must be rechecked)
- Yahoo developer application approval and real account OAuth consent are external. A missing `YAHOO_ACCESS_TOKEN` means authenticated Yahoo checks are skipped, not passed.
- Paid provider feeds are not prerequisites for the initial offline/public-feed acceptance path; any paid feed requires explicit approval and budget.
- Production hosting, app store distribution, billing, and production operations are separate release work and are not implied by repository implementation.

## 9. Completion ledger template

For every requirement/module, record:
- Requirement ID and acceptance criterion.
- Specification link.
- Source branch/commit and canonical destination path.
- Implementation state: absent / branch-only / consolidated / wired into decision path.
- Test state: absent / added / passed / failed / skipped / pending, with exact run and commit.
- Provider state: fixture / public live / authenticated live / unavailable.
- Known gaps, dependencies and owner action.
- Approval boundary, if any.

**Definition of done:** a requirement is only marked complete when code is consolidated, invoked by the intended product flow, covered by meaningful tests, verified on the exact integration commit, and—where applicable—validated against the real provider. Calibration and production readiness require separate empirical and operational evidence.


## 10. Consolidation work completed in this workspace (2026-12-24)

Workspace branch: `integration/dna-complete-reconciliation-2026-12-24`, created from `feature/team-storyline-snapshot-ledger-2026-12-18`.

The following source-branch capabilities have been copied or reconciled into this workspace:
- Pure hype/source-claim scoring and preseason team-dominance/storyline assessment modules, with their unit tests.
- Point-in-time evidence validation and league-truth decision-gate modules, with their unit tests.
- Competitive-urgency, injury-readiness, standings and injury-lineup safety-gate modules, with their unit tests and package exports.
- Persistent source-claim, source-relation, forecast-evaluation, adjudication-event, NFL-team and feed-fetch-audit models.
- Source intake/reliability services, source-feed configuration schema, repository helpers, RSS/Atom operations endpoints, and their tests.
- Source-claim and forecast-adjudication migrations renumbered after the existing sportsbook migration. The source migration parent was corrected to the actual existing revision `0015_sportsbook_market`; the earlier CI attempt against the incorrect parent failed and is not counted as a pass.
- Source-intelligence migration integrity test and source-intelligence documentation.
- Canonical master ledger linked from README.

### Integration status — not yet complete
- The new point-in-time and league-truth services are present with tests, but are not yet mandatory calls in the production start/sit and waiver request paths.
- The injury-lineup gate is present with tests, but is not yet called by the app's production start/sit endpoint.
- RSS polling returns human-review candidates and deliberately does not auto-create claims. A reviewed claim-classification/adjudication workflow and source-scorecard API/UI still need to be completed.
- Source reliability and preseason storyline primitives exist; scheduled source collection, durable end-to-end evidence-to-recommendation flow and calibrated predictive value are not yet proven.
- The full injury/urgency package still needs a compatibility review against the app's own evidence, player identity, standings and roster models.
- Several remaining branches/PRs still need file-level reconciliation, especially player identity/Yahoo bridge, point-in-time/league-truth, sportsbook market hardening, storyline snapshot, and the divergent anticipatory-intelligence feed package.
- No exact-head full CI result has been recorded for this workspace yet. A previous live-smoke run failed because its migration parent referenced a non-existent revision; the parent was corrected, and a new exact-head run is pending/awaiting execution.
- Yahoo authenticated tests remain externally blocked without developer approval and a valid access token. No paid feed was enabled.

No capability in this section is described as production-wired, provider-verified or calibrated unless a later exact-head ledger entry proves it.


## 11. Selective anticipatory intelligence port (2026-12-29)

Workspace branch: `integration/dna-impact-graph-port-2026-12-29`, child of `integration/dna-complete-reconciliation-2026-12-24` (draft PR #29). The source branch `dna/anticipatory-intelligence-engine` is highly divergent; no wholesale merge was performed.

### Implemented and exact-head CI verified

- Evidence-preserving bounded multi-hop player impact graph and opportunity candidate extraction.
- Late-season rookie opportunity assessment, explicitly gated by standings, sourced rookie qualification, and usage evidence.
- Team motivation watch signals for explicit clinch/elimination markers without inferring player rest.
- Contract event assessment and contract-change monitoring, including future-dated evidence rejection, incentive/contract-year/shutdown hypotheses, and descriptive pre/post usage comparison.
- Provider-neutral usage normalization, coaching/role trend assessment, nflverse snap-count ingestion, and snap-usage trends.
- Public ESPN NFL transaction feed adapter.
- Public ESPN market-line adapter; handle/ticket fields remain unknown unless explicitly supplied.
- Open-Meteo hourly kickoff forecast adapter, community stadium registry, and venue-matched weather orchestration.
- Package-level exports and regression tests for the added APIs.

### Verification evidence

- Exact branch head at verification: `6722a6393a950d77c995f02149c1fe61acb6126f`.
- GitHub Actions run `52644978221` passed on Python 3.11 and 3.12: **1,170 passed, 9 skipped, 8 warnings, 19 subtests passed** on each.
- API smoke passed with 35 documented OpenAPI paths and valid/missing/invalid bearer-token checks.
- Ruff lint, formatting, dependency audit, PostgreSQL migrations, immutability tests, and PostgreSQL backup/restore all passed.
- Backup/restore retained schema/version and persisted-record parity, including all 17 append-only triggers.

### Status boundary

These modules are **implemented and unit/CI verified on the named development branch**. They are not yet fully wired into the production decision request path, are not provider-verified on this exact branch head, and do not produce calibrated projection or win-probability adjustments. Public ESPN endpoints are undocumented; ESPN market/transaction, Open-Meteo, and community stadium data remain inferred evidence. No authenticated Yahoo test, Yahoo write, paid feed, production merge, or deployment is claimed.

### Remaining integration work

- Selectively reconcile remaining provider ingestion, historical market movement, and player/league identity modules from the divergent source branch.
- Connect new evidence modules to the D.N.A. orchestrator and decision APIs with league-scope, timestamp, source-authority, and conflict gates.
- Complete full-lineup matchup win probability, calibration, counterfactual evaluation, and immutable outcome adjudication.
- Complete authenticated league-pool top-five waiver ranking and opponent-aware transaction optimization.
- Finish human source-claim classification/adjudication and source scorecards.
- Review the nine skipped tests and eight warnings; verify their reasons and disposition before production release.
- Yahoo authenticated validation remains externally blocked pending developer approval and valid OAuth consent.


## Historical integration-branch reconciliation snapshot — 2026-12-30

The previous reconciliation status above is historical. The integration branch now includes the previously separate provider/shadow-intelligence package and the parallel model-version calibration work.

### Newly reconciled capability groups
- Provider-neutral feed ingestion, typed feed contracts, allowlisted HTTPS transport, polling cursors, retries, source-health tracking, alert history, and feed-fetch audit support.
- NFLverse public player-week statistics, snap/usage trends, historical contract backfill, and source-attributed market-history storage.
- Yahoo read-only schedule parsing, league truth normalization, scoring validation, projection baselines, and exact transaction-to-roster identity resolution.
- Read-only shadow readiness/preflight checks with explicit blockers for incomplete or stale evidence.
- Model-version-specific chronological calibration safeguards and counterfactual regret auditing.

### Exact-head verification
- Commit: `ae49adde30671e34b9485b35f13399d05e8bc71e`.
- [GitHub Actions run 52752756736](https://github.com/ejbm2001/Fantasy-System/actions/runs/52752756736) passed all four jobs.
- Python 3.11 and 3.12 each: **1,452 passed, 9 skipped, 1 warning, 37 subtests passed**.
- API smoke: 37 OpenAPI paths and valid/missing/invalid bearer-token checks passed.
- PostgreSQL: nine immutability tests passed; backup/restore preserved schema version, proof/snapshot record counts, and all 17 append-only triggers.
- Dependency audit, Ruff lint, and Ruff formatting passed.

### Remaining release gates
- Review and disposition the nine skipped tests and eight warnings.
- Obtain Yahoo developer approval and complete real OAuth/account acceptance; fixture-backed league truth is not provider-verified.
- Complete canonical cross-provider identity coverage without name-based guessing.
- Establish authoritative game/result finality and correction handling before scoring real outcomes.
- Connect external provider polling to approved credentials and live operational scheduling; no paid feed or unapproved endpoint is enabled by default.
- Keep contextual intelligence as provenance until each signal's impact is independently validated and calibrated.
- Complete prospective prediction calibration with real, timestamped outcomes before claiming reliable win probabilities or predictive superiority.
- Complete operator-run two-user tenant-isolation acceptance before production operation.

No production deployment, real Yahoo league transaction, or live paid-provider test is claimed by this update.

- The nine intentional skips in the SQLite matrix are PostgreSQL-only immutability tests; the dedicated PostgreSQL job reran all nine and passed. The single remaining test warning is an upstream Starlette/httpx deprecation from FastAPI's test client.


## Post-merge mainline verification — 2026-12-30

- Main merge commit: `45c668ca44444405a334feabf804780a5147dbd6`, merged through [PR #43](https://github.com/ejbm2001/Fantasy-System/pull/43).
- Post-merge main CI [run 52754581732](https://github.com/ejbm2001/Fantasy-System/actions/runs/52754581732) passed all four jobs.
- Python 3.11 and 3.12 each: **1,452 passed, 9 skipped, 1 warning, 37 subtests passed**.
- The nine skips in the SQLite matrix are database-specific; the dedicated PostgreSQL job ran both suites and passed **all 9 PostgreSQL immutability tests**.
- PostgreSQL backup/restore passed and preserved all 17 append-only triggers. Dependency audit, Ruff, migrations, and API smoke passed.
- Public NFLverse live-feed smoke [run 52754209720](https://github.com/ejbm2001/Fantasy-System/actions/runs/52754209720) passed: 26,506 player records imported; 3 GSIS rows remained unmatched. 2025 Week 18 returned 1,066 player-week rows and 2026 Week 15 returned 1,099. Both previews reported `scoring_performed: false` and `writes_performed: 0`. No predictions were seeded in the disposable database, so this validates retrieval and safe preview, not scoring accuracy.

**Still not production:** Yahoo developer approval/OAuth, paid-feed credentials/entitlements, complete canonical identity coverage, authoritative result finality/corrections, prospective probability calibration, and operator-run tenant-isolation acceptance remain outstanding. No Yahoo roster write or deployment has occurred.
