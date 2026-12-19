# D.N.A. Anticipatory Intelligence Engine
## Product requirements and implementation blueprint

**Status:** Requirements captured; selected foundational components implemented and CI-verified as recorded in the completion ledger.
**Branch:** `dna/anticipatory-intelligence-engine`
**Decision objective:** Maximize matchup-specific fantasy win probability and decision value, not raw projected points alone.

## 1. Architecture

Build five connected intelligence engines that feed the D.N.A. Orchestrator and Win Probability Engine:

1. **NFL Event Intelligence** — injuries, transactions, depth-chart changes, coaching decisions, personnel moves, and organizational intent.
2. **Player Opportunity Intelligence** — workload, usage, role changes, injury beneficiaries, breakout signals, fatigue, and declining roles.
3. **Matchup & Environment Intelligence** — defensive weaknesses, game scripts, Vegas totals/spreads, weather, venue, offensive line/supporting personnel, and schedule context.
4. **Competitive Advantage Intelligence** — waiver opportunities, roster optionality, opponent roster needs, transaction timing, and playoff strategy.
5. **Prediction & Learning Intelligence** — prediction ledger, calibration, backtesting, counterfactual review, error analysis, and documented model corrections.

All engines share evidence, timestamps, provenance, confidence, and uncertainty. The Orchestrator resolves conflicts and applies the Decision Safety Gate.

## 2. Required intelligence capabilities

### 2.1 Coaching Intent & Scheme Intelligence
Track coaching/coordinator changes, play-calling tendencies, personnel packages, scheme fit, role assignments, and credible indications of changing trust. Separate observed changes from inferred intent.

### 2.2 Injury Domino Effect Intelligence
Model direct and downstream effects across offense and defense, including replacement opportunities, offensive-line effects on backs/QBs, coverage effects on receivers/tight ends, defensive-front effects on opposing rushing, and pace/play-selection effects.

### 2.3 Hidden Usage Intelligence
Evaluate snaps, routes, route participation, target share, carries, red-zone/goal-line work, third-down and two-minute usage, personnel groupings, and opportunity trends. Separate volume from efficiency and small-sample noise.

### 2.4 Usage Trend & Coaching Evidence
Compare supplied baseline and recent game windows for snap share, route participation, target share, carries, targets, red-zone touches, and goal-line touches. Require minimum sample sizes, consistent player/team identity, unique game IDs, valid metric ranges, and fresh evidence. Material increases/decreases create review flags; future role effects remain inferred even when the underlying statistics are verified.

Represent coaching changes with separate observed-change and possible-usage-implication fields. Assess evidence status, freshness, and conflicts without converting a coach quote or scheme observation into a guaranteed workload prediction. Live discovery and scheme modeling remain future work. A provider-neutral usage payload normalizer accepts only explicit nested-field mappings backed by licensed-access and schema-review attestations; no vendor-specific usage field names are assumed.

### 2.5 Defensive Weakness Identification
Identify opponent vulnerabilities by position, personnel, scheme, coverage, front, pressure, and recent availability. Evaluate player-specific fit.

### 2.6 Game Script Prediction
Estimate plausible game states and effects on pass/rush rate, pace, volume, and scoring. Use spreads, totals, tendencies, personnel, and matchup as evidence, not deterministic truth.

### 2.7 Market Movement Intelligence
Track game totals, spreads, line movement, and licensed player markets. Markets are supplementary and cannot override verified role, injury, league-scoring, or matchup evidence.

### 2.8 Player Fatigue & Performance Decline
Track workload, efficiency, availability, reliable explosiveness proxies, practice participation, and role. Do not diagnose injury/fatigue from performance alone.

### 2.9 Schedule Advantage Forecasting
Evaluate remaining schedule, fantasy playoff weeks, opponent tendencies, venue, travel/rest, weather, and role stability using the user's actual league format/settings.

### 2.10 Opponent Roster Intelligence
With authorized league data, analyze opponent needs, flexibility, bench depth, bye/injury exposure, and waiver demand. Blocking must not sacrifice user roster value without quantified rationale.

### 2.11 Player Breakout Early-Warning System
Detect converging leading indicators: increasing usage, role clarity, teammate absences, coaching changes, supporting personnel, matchup, and market movement. Require minimum evidence and detect false positives.

### 2.12 Counterfactual Decision Intelligence
Compare each action with no action and realistic alternatives, including drop cost, lineup/bench effects, schedule, opponent impact, roster constraints, and matchup-specific win-probability change. Show ranges when uncertain.

### 2.13 Self-Learning Prediction & Correction Engine
Maintain an immutable, timestamped Prediction Ledger with inputs, provenance, model version, confidence, predicted range, and outcome. Evaluate calibration, decision value, and subgroup performance without leakage; use champion/challenger evaluation.


### 2.14 Contract, Incentive & Motivation Intelligence
Track verified contract extensions, new-team deals, raises, guarantees, restructures, franchise tags, options, contract-year status, holdouts, negotiations, and player/team incentive milestones. A new deal may create a production-boost hypothesis through role security, financial motivation, team commitment, or changing opportunity, but must never be treated as causal proof. Test the hypothesis against pre/post usage, efficiency, health, coaching, scheme, age, role, team context, and comparable historical cases. Track incentive thresholds and end-of-season reduced-usage/rest/shutdown risk separately. Distinguish confirmed terms from reporting and inference; do not allege intentional bonus avoidance without reliable evidence. Every signal carries provenance, retrieval time, evidence status, freshness, and an explicit unknown/uncalibrated state where appropriate.


### 2.16 NFL-Wide Contract Monitoring & Post-Signing Outcome Review
Maintain a provider-neutral normalized contract snapshot for relevant NFL players across all 32 teams. Preserve stable player identity, team, position, signing date, contract type, years, total value, APY, guarantees, free-agency year, source, retrieval time, and evidence status. Detect first-seen deals, extensions, team changes, compensation increases, guarantee increases, and revised terms; deduplicate unchanged snapshots and reject identity mismatches or impossible values. Historical contract datasets may seed backfill, while live changes require current source validation. Compare pre/post contract usage windows (snaps, routes, carries, targets, fantasy points) only when windows are chronological, non-overlapping, and meet minimum sample sizes. These comparisons are descriptive, not causal; control for role, age, health, coaching, scheme, team, teammate availability, and season context before any production hypothesis is considered. Do not emit fantasy-point boosts or probabilities until validated backtesting and calibration exist.

### 2.15 Contract Announcement Early-Warning
Flag material contract events promptly for review and route them to player opportunity, usage, projection, waiver, trade, and playoff decision layers. Record the prediction before outcomes and evaluate actual changes in snaps, routes, touches, targets, efficiency, availability, and fantasy production. Alerts are not projections; production effects and probabilities remain unestimated until supported by validated data and backtesting.

## 3. Cross-cutting operating requirements

- Proactively scan the NFL for material injuries, transactions, role changes, coaching signals, underperformance, and opportunities.
- Link direct and cascading beneficiaries when players are injured, return, lose role, or underperform.
- Treat transactions as signals to investigate, never proof of future usage; consider timing, team need, plausible workload, and schedule.
- Label claims verified/inferred/unknown; attach source and retrieval timestamp; surface conflicts.
- Revalidate time-sensitive injuries, inactives, depth charts, weather, and market lines before advice.
- Enforce league/account isolation and verified scoring, roster, playoff, and transaction settings.
- Explain why, pros, cons, risks, uncertainty, alternatives, and matchup-specific decision value.
- Keep recommendations overridable; never execute roster moves without authorization.
- Do not imply calibrated probabilities until supported by backtesting.
- Minimize retained data and apply access controls/audit logs.

## 4. Standard opportunity assessment

Assess trigger/source quality; facts vs hypotheses; direct/cascading beneficiaries; role/workload pathway; coaching trust; matchup/environment/schedule; league scoring/roster fit; acquisition/drop costs and alternatives; uncertainty/downside/invalidation triggers; and expected matchup win-probability impact when supported.

## 5. Required output contract

Every actionable recommendation includes recommendation/deadline; verified evidence/source/retrieval time; inferred signals/unknowns; role explanation; matchup/schedule; pros/cons/risks/alternatives including no action; supported confidence range; methodology/version and win-probability impact range when available; and recheck triggers.

## 6. Implementation sequence

1. Baseline and provider/league data contracts.
2. Event/injury ingestion, provenance, direct and cascading impact graph.
3. Evidence-gated event assessment and qualitative opportunity triage.
4. Usage, coaching/scheme, underperformance and breakout intelligence.
5. Contract/incentive event tracking and evidence-gated early-warning flags.
6. Matchup, game-script, Vegas, weather and schedule context.
7. Waiver, opponent roster and counterfactual decision layer.
8. Prediction ledger, calibration, backtesting and champion/challenger.
9. Operational hardening, freshness, source conflicts, isolation and regression.

## 7. Acceptance criteria

- Injury, transaction, return, role-loss and underperformance events yield traceable direct/cascading candidates.
- NFL-wide scans surface candidates without user-supplied names.
- Observed facts are separated from inferred coaching/usage signals.
- Contract changes, contract-year signals, incentives and shutdown signals retain sourced terms, timestamps, freshness and evidence status.
- Contract-related production hypotheses are measured against actual usage and outcomes; no causal boost or probability is claimed without backtesting.
- Matchup, market, weather and schedule inputs retain provenance/timestamps.
- Waiver/start-sit choices compare action, alternatives and no-action using verified league settings.
- Missing/conflicting critical inputs lower confidence or block unsafe advice.
- Predictions are stored before outcomes and evaluated with leakage-resistant tests.
- Calibration is measured by decision type/confidence band.
- League isolation, permissions, auditability and user override are tested.
- Regression covers stale/conflicting evidence, late injuries, transaction limits, playoff formats and unavailable players.

## 8. Delivery and verification

See [the completion ledger](./COMPLETION_LEDGER.md). Requirements are not implementation evidence; code is not passing-test evidence. Live provider validation and production operations remain external gates.

## 9. Development guardrails

- Work only on the approved development branch until explicit authorization otherwise.
- Batch related tasks and parallelize independent work.
- Run focused and full regression tests; record exact results and gaps.
- Never merge or deploy without explicit user approval.

### 2.17 Historical NFL Contract Backfill Source
Use the nflverse historical contracts CSV release sourced from OverTheCap as a year-granular backfill input. Preserve the documented player, position, team, active-contract flag, signed year, years, total value, APY, guarantees, GSIS/OTC identity, retrieval timestamp, and source provenance. Convert documented monetary values from millions to integer USD only after finite/non-negative validation. Do not fabricate an exact signing date from year_signed. Treat this third-party historical dataset as inferred evidence until independently corroborated; do not use a historical row by itself as a new live contract alert or a production-boost trigger. Live contract announcements require a separate current, timestamped source and explicit evidence validation.
