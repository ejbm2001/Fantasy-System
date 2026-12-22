# D.N.A. Intelligence Module Completion Matrix

**Purpose:** This is the authoritative inventory of the intelligence capabilities required for D.N.A. It prevents the application reconstruction from stopping at API startup while decision intelligence remains absent. A module is not complete merely because a file or class exists.

## Completion contract

Every module must pass all applicable gates before it is marked complete:

1. **Specified:** inputs, outputs, ownership, dependencies, failure behavior, evidence requirements, and decision impact are documented.
2. **Implemented:** real logic exists; no empty stubs, fabricated data, or hard-coded recommendations.
3. **Evidence-safe:** every consequential input carries source, retrieval time, identity, freshness, and verified/inferred/unknown/conflicted state as appropriate.
4. **Integrated:** the D.N.A. orchestrator calls it through explicit contracts, and its output reaches the intended decision workflow.
5. **Tested:** unit, boundary, failure, stale/conflict, cross-tenant, and integration tests pass as applicable.
6. **Calibrated:** any probability, projection adjustment, ranking, or confidence output is validated against held-out outcomes before influencing recommendations.
7. **Operationally observable:** logs/metrics expose source failures, latency, data gaps, conflicts, model version, and decision trace without leaking secrets or cross-tenant data.

Use these statuses in the project ledger: **Designed**, **Implemented (isolated)**, **Integrated**, **Tested**, **Calibrated**, **Production verified**. Never infer a later status from an earlier one. Keep uncalibrated experimental outputs explanatory-only.

## A. Intelligence orchestration and decision safety

- [ ] D.N.A. Orchestrator: coordinates league truth, identity resolution, evidence retrieval, feature modules, scenarios, decision gates, and explanations.
- [ ] Evidence-Weighted Ensemble: combines independent, quality-weighted evidence/model inputs; handles disagreement and missing inputs explicitly.
- [ ] League Truth Lock: authenticated owner + provider + league + team + season + scoring/settings + roster/opponent context; fail closed on mismatch or stale data.
- [ ] Decision Safety Gate: blocks consequential output when required identity, roster, settings, availability, freshness, or evidence is missing/conflicted.
- [ ] Decision Value optimizer: optimize matchup-specific win probability and roster utility, not raw projected points alone.
- [ ] Win Probability Engine: matchup-specific probability distributions with uncertainty decomposition and calibration.
- [ ] Counterfactual Fantasy engine: compare alternative lineups, pickups, drops, trades, and scenario paths against a common verified baseline.
- [ ] Recommendation explanation: evidence, timestamp, confidence, pros/cons, risks, alternatives, assumptions, and reason for any blocked decision.
- [ ] User strategy controls: conservative/balanced/aggressive modes and explicit user overrides, with authorization and audit trail.
- [ ] FLEX/slot optimizer: preserve eligibility and scarce positional flexibility; only move players into legal roster slots.
- [ ] Opponent-aware optimizer: model opponent lineup, roster needs, available pool, and blocking opportunities without inventing intent.

## B. League, identity, roster, and provider truth

- [ ] Yahoo OAuth lifecycle: secure state, PKCE/state validation as supported, callback validation, encrypted token storage, refresh, expiry, revocation, replay protection, tenant isolation.
- [ ] Yahoo API/import adapters: league, team, roster, scoring/settings, standings, matchup, transactions, free agents, and availability; pagination/rate-limit/retry/partial failure.
- [ ] Multi-league isolation: Return of the Masters and House of Pain remain separate by owner/provider/league/team/season; no cross-league cache or query leakage.
- [ ] League configuration fingerprint: hash scoring, roster slots, playoff rules, and provider settings; invalidate decisions when configuration changes.
- [ ] Canonical NFL identity graph: player/team IDs, provider crosswalks, alias resolution, collision detection, position/team changes.
- [ ] Roster eligibility: provider-verified roster slot eligibility, lineup constraints, IR/bye/played/locked/inactive rules.
- [ ] Transaction and waiver availability: current provider pool, ownership, claim priority/budget, roster legality, and transaction status.
- [ ] Source registry and evidence firewall: explicit source/category authority, provenance, freshness, conflict detection, source reliability, and fail-closed behavior.

## C. Player, team, role, and supporting-cast intelligence

- [ ] Player usage: snaps, routes, targets, target share, carries, touches, red-zone/goal-line work, air yards, separation, YAC, workload trends.
- [ ] Role/depth-chart change detection: starters, rotations, role changes, practice participation, coaching statements, and actual snap/usage confirmation.
- [ ] Supporting Cast Impact & Dependency Graph: evidence-derived teammate dependencies for QB/RB/WR/TE/K/DEF; replacement quality and role-specific effects.
- [ ] Injury Domino engine: propagate verified injuries/returns through line, protection, route tree, target competition, backfield, and defensive roles; avoid double counting.
- [ ] Offensive-line intelligence: continuity, starter availability, pass protection, pressure, run-blocking/rushing lanes, replacement quality.
- [ ] Coaching and scheme intelligence: play caller, coordinator/head coach changes, pace, pass/run tendencies, personnel, scheme fit, and adaptation.
- [ ] Defensive weakness/matchup engine: opponent tendencies by position, coverage, pressure, run defense, red-zone, and personnel.
- [ ] Fatigue, decline, travel, rest, and schedule context: evidence-supported workload and situational effects.
- [ ] Team cascade engine: connect player availability/role changes to team-level scoring, pace, and teammate opportunities.

## D. Game environment, market, and scenario intelligence

- [ ] Vegas market: totals, spreads, team totals, player props, opening/current movement, source timestamps, and market disagreement.
- [ ] Handle-versus-ticket intelligence: public ticket share versus money/handle share for totals, spreads, and underdogs; preserve source definitions and sample time.
- [ ] Pregame game-script forecasts: competing scripts with probabilities, assumptions, and uncertainty; scripts are hypotheses, never certainties.
- [ ] Script-breaker analysis: postgame compare locked scripts to observed game state and identify why the forecast failed.
- [ ] Weather/stadium engine: wind/gusts, temperature, precipitation, roof/surface, venue, and forecast timing.
- [ ] Kicker-specific weather gate: separate kicker conditions and range/attempt context; block unsupported adjustments.
- [ ] Division matchup logic: division-specific familiarity and matchup evidence; no blanket division assumptions.
- [ ] Scenario engine: correlated player/team/game outcomes, injury and role branches, opponent response, and counterfactual comparison.

## E. Motivation, incentives, and season-state intelligence

- [ ] Contract and incentive tracker: expiring deals, extensions, restructures, guarantees, bonuses, incentives, options, tags, holdouts, trades, and negotiations.
- [ ] Motivation/context evaluator: evaluate documented incentives and role implications without assuming motivation guarantees performance.
- [ ] Veteran shutdown/rest tracker: playoff elimination, team statements, veteran rest, injury management, and actual practice/usage evidence.
- [ ] Eliminated-team rookie opportunity tracker: monitor highly rated rookies and promising young players for snaps, starts, touches, routes, targets, and expanded roles after elimination.
- [ ] Preseason storyline tracker: track all 32 teams' major narratives and verify against subsequent depth chart, role, and usage.
- [ ] Hype-versus-reality/source reliability: compare media/analyst/public claims to outcomes; score source track record without treating sentiment as performance evidence.

## F. Transaction Intent & Opportunity and waiver intelligence

- [ ] Transaction Intent & Opportunity gate: team urgency, roster weakness, injury/inactive/depth changes, returning players, underperformance, role/workload and playoff timing.
- [ ] Position-specific waiver ranks: top five priority adds per position from the verified available pool, with league scoring and roster fit.
- [ ] Add/drop counterfactuals: explicit drop candidate, projected range, roster cost, short/long-term value, temporary/permanent classification.
- [ ] Opponent blocking adds: assess rival roster needs and verified availability; explain strategic value and opportunity cost.
- [ ] Rival transaction monitoring: adds/drops, injuries, roster churn, and changes that alter opponent or waiver strategy.
- [ ] Alerting: notify only on material changes; identify what changed, source/time, impact, and whether prior advice is invalidated.

## G. Prediction proof, calibration, and adaptive learning

- [ ] Prediction Ledger: immutable pre-event records for lineup, waiver, trade, game-script, projection, and matchup predictions.
- [ ] Outcome capture: verified post-event results with identity/league/scoring context and correction history.
- [ ] Calibration reports: reliability curves/Brier or suitable metrics for probabilities; position/decision/source/model slices and sample-size warnings.
- [ ] Champion/challenger evaluation: versioned models, reproducible holdouts, leakage prevention, and promotion gates.
- [ ] Adaptive learning loop: retrain only from validated outcomes; monitor drift and regression; preserve rollback.
- [ ] Public correction/miss ledger: transparent explanations and correction trail, subject to privacy and security controls.

## H. Product, security, reliability, and release

- [ ] User-facing Today’s Edge / Find My Edge / Optimize My Team workflows and Home / My Team / Rankings / Projections / Waivers / Trade Analyzer / Tools / More navigation.
- [ ] Premium responsive mobile experience, accessible controls, multilingual UI, and review translation.
- [ ] Authentication, authorization, tenant isolation, encryption, secret handling, audit logs, and privacy controls.
- [ ] Provider resilience: rate limits, backoff, retries, circuit breaking, partial-data handling, cache invalidation, and source health.
- [ ] System acceptance suite: security, account isolation, data integrity, decision safety, failure recovery, and reproducibility.
- [ ] Operational monitoring: source freshness, ingestion lag, model health, decision traces, calibration drift, and alerting.
- [ ] Compliance firewall and controlled release: no unauthorized actions, explicit user approval for consequential external changes, rollback and deployment evidence.

## Completion rule

D.N.A. is not intelligence-complete when the API merely starts or tests pass for isolated utilities. All applicable modules above must be implemented, integrated, tested, and (where they influence probabilities or recommendations) calibrated. External blockers such as Yahoo approval must be listed separately; they do not excuse building safe mock/fixture-based workflows, but they do prevent claims of live-provider verification.


## Verified implementation ledger (2026-12-22)

| Capability | Repository evidence | Current status | Not yet established |
|---|---|---|---|
| Prediction persistence | `app/db/predictions.py`, persistence tests | Implemented (isolated); CI run for prior commit passed | API integration, tenant-scoped outcome route, DB-level immutability |
| Prediction capture | `app/services/prediction_ledger.py`, ledger tests | Implemented (isolated); CI run for prior commit passed | End-to-end capture/read/score workflow |
| Prediction outcome capture | `app/services/prediction_outcomes.py`, outcome tests | Implemented (isolated); CI pending at time of ledger update | Verified production box-score ingestion, correction workflow, calibration reports |
| Supporting-cast risk | `app/services/supporting_cast_impact.py`, focused tests | Implemented (isolated) | Dependency graph inference, calibrated player impact, orchestrator integration |
| Market context | `app/services/market_intelligence.py`, focused tests | Implemented (isolated); CI verification pending | Provider ingestion, line history, minimum-sample policy, calibration, orchestrator integration |

| Game-script forecast and script breaker | `app/services/game_script_intelligence.py`, focused tests | Implemented (isolated); CI verification pending | Verified historical outcome pipeline, calibration, orchestration integration |

These statuses are intentionally conservative. No isolated module is treated as integrated or production-ready merely because its unit tests pass.

| Transaction opportunity scoring | `app/services/transaction_opportunity.py`, focused tests | Implemented (isolated); CI verification pending | Provider/league roster integration, position-specific rankings, add/drop counterfactuals, calibration, orchestrator integration |

| OAuth state capability | `app/db/models.py`, `app/services/oauth_state.py`, focused tests | Implemented (isolated); CI verification pending | Full OAuth callback/PKCE/token-vault integration and end-to-end provider verification |

| OAuth token vault | `app/db/models.py`, `app/services/oauth_token_vault.py`, focused tests | Implemented (isolated); CI verification pending | OAuth callback/refresh orchestration, key rotation, provider revocation, end-to-end verification |

| API bearer authentication | `app/schemas/identity.py`, `app/services/auth.py`, focused tests | Implemented (isolated); CI verification pending | Trusted issuer/key provisioning, key rotation, token issuance/refresh, full route-level tenant isolation |


## Expanded implementation ledger (2026-12-22)

| Capability | Implementation | Status after CI run 51075300074 | Integration / calibration gap |
|---|---|---|---|
| API startup and schemas | `app/main.py`, `app/schemas/*` | Implemented; startup import tested | Full route-level tenant isolation still expanding |
| Authenticated tenant identity | `app/services/auth.py`, `app/schemas/identity.py` | Implemented; auth boundary tested | Trusted token issuer, account lifecycle, key rotation |
| Yahoo OAuth and API adapters | `yahoo_oauth.py`, `yahoo_api.py`, `yahoo_import.py`, `yahoo_league_import.py`, `yahoo_roster.py` | Implemented; parsers tested | App approval, callback round-trip, PKCE, rate-limit/pagination, verified league reconciliation |
| Roster eligibility | `roster_eligibility.py`, `YahooRosterPlayerRow` | Implemented; tenant/slot tests pass | Fresh opponent roster and transaction/free-agent pool |
| Start/sit engine | `decision_engine.py`, `scenario_engine.py`, `orchestrator.py` | Implemented; orchestration and scenario tests pass | Calibrated win probability, matchup-level utility, full evidence graph |
| Prediction proof | `prediction_ledger.py`, `prediction_outcomes.py`, outcome API | Implemented; tenant checks and immutable ORM tests | Provider-verified actual stats and correction ledger |
| Start/sit proof | `start_sit_accuracy.py`, outcome API | Implemented; postgame and tenant tests pass | Provider-verified score feed |
| Waiver proof | `waiver_accuracy.py`, waiver outcome API | Implemented; tenant/horizon tests pass | Verified acquisition status and player score ingestion |
| Accuracy reporting | `accuracy_reports.py`, `prediction_calibration.py` | Implemented; descriptive metrics tested | Held-out samples and probability calibration |
| Evidence ensemble / Win probability / Decision Value / Counterfactual | `evidence_ensemble.py`, `win_probability.py`, `decision_value.py`, `counterfactual.py` | Implemented (isolated); CI tests pass | Full orchestrator integration and calibration |
| Player / team intelligence | `injury_domino.py`, `usage_intelligence.py`, `role_change.py`, `offensive_line.py`, `team_cascade.py`, `fatigue_schedule.py` | Implemented (isolated); CI tests pass | Provider feeds, dependency graph quality, position-specific calibration |
| Scheme / opponent / environment | `coaching_scheme.py`, `defensive_matchup.py`, `weather_intelligence.py`, `division_matchup.py`, `market_intelligence.py`, `game_script_intelligence.py` | Implemented (isolated); CI tests pass | Provider ingestion, source reliability, scenario orchestration |
| Motivation / season state | `motivation_intelligence.py`, `rookie_opportunity.py`, `preseason_storyline.py`, `hype_reality.py`, `event_anticipation.py` | Implemented (isolated); CI tests pass | 32-team evidence feeds, source validation, outcome calibration |
| Transaction intelligence | `transaction_opportunity.py`, `opponent_strategy.py`, `waiver_ranker.py` | Implemented (isolated); CI tests pass | Yahoo free-agent/transaction pool, position ranks from league-specific scoring, add/drop counterfactuals |
| Adaptive learning | `adaptive_learning.py` | Implemented (isolated); CI tests pass | Real holdout datasets, model registry, drift monitoring, rollback |

All statuses above are limited to the exact evidence in the named CI run. No isolated intelligence module is marked integrated or production verified.
