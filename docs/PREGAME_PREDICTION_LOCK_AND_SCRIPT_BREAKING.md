# Pregame Prediction Lock and Script-Breaking Intelligence

## Status

- Product requirement: approved by the product owner in conversation.
- Repository artifact: specification on `feature/pregame-prediction-lock`.
- Runtime implementation: not yet implemented or verified.
- Production/live operation: not enabled.
- Merge/deployment: not authorized.

## Purpose

Generate a timestamped, evidence-backed forecast before each NFL game begins; preserve that forecast as an immutable baseline; then continuously challenge it with live evidence. The system predicts possible game flows and fantasy consequences. It does not claim that NFL games are predetermined or that outcomes can be controlled.

## 1. Pregame Prediction Lock

For every game, create a forecast before the official kickoff time. Store the kickoff time in UTC and the forecast creation time in UTC. Reject or mark as late any forecast created at or after kickoff; never label a post-kickoff forecast as pregame.

The locked forecast must include:

- Game identity, season/week, scheduled kickoff, venue, and data-as-of timestamp.
- Evidence inputs with provider/source identity, retrieval timestamp, freshness, and verification status.
- Market context where licensed/available: spread, total, implied team totals, and movement history. Market data is evidence, not truth.
- Confirmed/inferred/unknown player availability, depth-chart role, expected participation, injuries, offensive line and supporting personnel.
- Coaching and scheme tendencies, matchup strengths/weaknesses, weather/roof conditions, and relevant team/player usage.
- At least three distinct game-flow scenarios when evidence supports them; otherwise explain why fewer scenarios are defensible.
- Scenario probabilities that are non-negative and sum to 1.0 (within a defined numeric tolerance).
- For each scenario: expected score range, pace/play volume, pass/rush balance, lead/trail state, and key inflection points.
- Player-level fantasy outcome distributions and expected role/usage under each scenario, not only a single point projection.
- League-scoring-aware implications for lineup, waiver, defense, and kicker decisions when the user's verified league configuration is available.
- Confidence, uncertainty, key assumptions, alternative explanations, and evidence gaps.

The original forecast is append-only and immutable after kickoff. Corrections to pregame data are stored as separately timestamped amendments; they must not silently rewrite what the system knew at the original lock time.

## 2. Script-Breaking Intelligence

After kickoff, compare verified live observations with the locked scenarios. Continuously test for:

- Score, pace, play volume, and pass/rush rate divergence.
- Unexpected snap share, routes, targets, carries, red-zone work, or personnel usage.
- Injury and in-game availability changes.
- Coaching, protection, coverage, and defensive adjustments.
- Weather or game-environment changes.
- Unexpected turnovers, special-teams events, and score-state changes.

For every detected deviation, record the observation, source and timestamp, affected assumptions, alternative explanations, confidence, and the scenarios whose probabilities should rise or fall. Distinguish a genuine signal from small-sample noise. Do not overreact to one play without supporting evidence.

## 3. Counter-Script Decision Engine

Recalculate player-level outcome distributions and actionable fantasy recommendations when material evidence changes. Evaluate lineup alternatives, roster eligibility, scoring rules, matchup win probability, and the cost of changing a prior decision. Clearly separate a live recommendation from the immutable pregame forecast.

## 4. Prediction Ledger and calibration

Retain the locked forecast, every subsequent update, and the final observed outcomes. Evaluate:

- Scenario probability calibration (including Brier score and log loss where appropriate).
- Game-level outcome and score-range calibration.
- Player projection error and distribution coverage.
- Usage/role forecast accuracy.
- Detection lead time for meaningful script deviations.
- Decision quality and matchup win-probability calibration.

Report results by season, week, team, player role, scenario type, and forecast horizon when sample sizes permit. Never claim an accuracy improvement without measured out-of-sample evidence.

## 5. Safety, data integrity, and tenant isolation

- Enforce authenticated owner/league isolation for all stored forecasts and recommendations.
- Use verified league scoring and roster settings; if missing or conflicting, label the affected recommendation as blocked or provisional.
- Preserve source provenance, retrieval timestamps, model/version identifiers, and reproducibility metadata.
- Prevent post-kickoff information from leaking into pregame forecasts or backtests.
- Treat provider outages, stale feeds, and uncertain player status explicitly.
- Do not fabricate probabilities, sources, player availability, or game events.
- Do not present betting-market movement, coaching tendencies, or narrative theories as proof of predetermined outcomes.

## 6. Acceptance tests

1. A pregame forecast is timestamped before kickoff and can be retrieved unchanged afterward.
2. A forecast attempt at/after kickoff cannot be marked pregame.
3. Scenario probabilities are validated and sum to 1.0 within tolerance.
4. Missing/stale/conflicting evidence is surfaced and reduces confidence or blocks unsafe recommendations.
5. A live observation creates a separate, timestamped update without mutating the lock.
6. Script-breaking alerts identify the evidence, deviation, uncertainty, and affected player/scenario.
7. No live-only data enters a pregame forecast or historical pregame backtest.
8. Two Yahoo leagues belonging to one user remain isolated by league identity and configuration.
9. Different users cannot read or mutate each other's forecasts.
10. Forecasts, updates, and outcomes feed reproducible calibration reports.
11. Tests cover delayed kickoff changes, duplicate events, provider retries, out-of-order events, and partial feed outages.
12. Recommendations remain evidence-gated and user-overridable.

## 7. Implementation sequence

1. Audit existing prediction, scenario, evidence, and database models before adding parallel abstractions.
2. Define versioned forecast and scenario schemas plus immutable lock/update persistence.
3. Add pregame generation and kickoff guard.
4. Add live observation ingestion and deviation detection.
5. Add counter-script recalculation and recommendation safety gates.
6. Add Prediction Ledger calibration and regression tests.
7. Run unit, integration, tenant-isolation, and temporal-leakage tests against a controlled test database.
8. Demonstrate a replay/backtest before any live league recommendation is enabled.

## Completion ledger

| Work item | Status |
|---|---|
| Permanent product requirement recorded | Complete |
| Repository specification committed to feature branch | Complete |
| Hype-versus-reality and source track-record specification | Complete (design only; runtime not implemented) |
| Runtime implementation | Not started |
| Automated tests | Not started |
| Executed verification | Not started |
| Live Yahoo league integration | Not started |
| Merge/deployment | Not authorized |
