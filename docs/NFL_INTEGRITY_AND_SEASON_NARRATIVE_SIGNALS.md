# NFL Game Integrity, Anomaly Detection & Season Narrative Signals

## Status

**Research specification — not yet an implemented or validated predictive feature.** This document authorizes a permanent D.N.A. research track. It does not assert that NFL games are fixed or that media storylines predict outcomes.

## Purpose

Identify repeatable, measurable game-to-game patterns that improve player-stat distributions, matchup forecasts, and fantasy decisions. Treat integrity anomalies and season narratives as hypotheses to test, not assumptions.

## Signal families

1. **Officiating and rule enforcement**
   - Penalties by crew, team, venue, home/away status, quarter, score state, and penalty type.
   - Independently documented missed calls, replay reversals, and high-leverage enforcement where reliable data exists.
   - Adjust for team style, discipline, play volume, opponent, and game state.
2. **Game-changing events**
   - Fourth-down decisions, turnovers, special-teams swings, clock/timeout decisions, and late-game play calling.
   - Separate coach/player decision quality from outcome luck.
3. **Statistical anomalies**
   - Player and team residuals versus point-in-time expectation, including tails, repeated outliers, and correlated shifts.
   - Position-specific patterns for QB, RB, WR, TE, K, DEF/ST and IDP where data coverage permits.
4. **Market discrepancies**
   - Pregame line/total/spread snapshots with verified timestamps and licensed provenance.
   - Closing lines are retrospective benchmarks only, never substituted for information available at forecast time.
5. **Integrity indicators**
   - Publicly documented investigations, disciplinary actions, betting violations, and independently corroborated integrity reports.
   - Never infer misconduct from a surprising score, betting movement, or isolated officiating error.
6. **Season narrative/context**
   - Track media narratives and objectively verifiable season arcs: coaching changes, quarterback transitions, comeback campaigns, roster rebuilds, revenge-game framing, playoff pressure, contract situations, and major injuries.
   - Store narrative claims with source, timestamp, confidence, and a distinction between fact, interpretation, and speculation.
   - Convert narrative into candidate measurable mechanisms only: snap share, route participation, target/carry share, pace, fourth-down aggressiveness, usage, depth-chart changes, player availability, and coaching tendencies.

## Prediction and evidence rules

- All features must be available at the actual forecast cutoff. No future results, postgame reports, retrospective narrative labels, closing lines, or later injury revisions may leak into a pregame feature set.
- Keep source timestamp, retrieval timestamp, publication timestamp, source/license status, team/player identity mapping, and confidence.
- Use strict point-in-time features for the primary model. Proxy or incomplete historical data belongs in a separate sensitivity/ablation track and must never silently enter the production feature set.
- Residualize or stratify for opponent strength, roster quality, injuries, weather, venue, rest, game script, coaching, pace, and team/player opportunity.
- Test whether a signal adds predictive value beyond existing features with walk-forward, season-held-out evaluation and multiple-hypothesis controls.
- Measure fantasy-relevant impact using player stat distributions, calibration, MAE/RMSE, ranking quality, Brier/log loss, matchup win-probability calibration, and decision regret where ground-truth league data exists.
- Require minimum sample sizes, uncertainty intervals, robustness checks, negative controls, and independent replication.
- Do not promote any feature or model based on in-sample significance, a compelling story, or retrospective fit alone.
- A flagged anomaly is an **investigative signal**, not a conclusion of fixing, collusion, or intentional manipulation.
- Storyline context is **not a motivational multiplier**. It may influence projections only when a measurable causal pathway is supported and out-of-sample value is demonstrated.

## Proposed pipeline

1. Ingest raw event, play-by-play, penalty, participation, injury, depth-chart, roster, weather, market, and public integrity data with provenance.
2. Build point-in-time snapshots and canonical team/player/referee identities.
3. Generate descriptive anomaly reports with expected-value baselines and uncertainty.
4. Run confounder-adjusted, leakage-safe tests and negative controls.
5. Produce a candidate-signal ledger: hypothesis, evidence, sample, effect size, uncertainty, holdout result, failure modes, and promotion status.
6. Keep candidate signals in shadow/challenger mode until they pass the promotion gate.
7. If validated, feed only the supported measurable features into the appropriate position or matchup engine and retain a full audit trail.

## 2026 season narrative — initial dated snapshot

As of December 31, 2026, media coverage identifies several prominent storylines, including the Aaron Rodgers–Mike McCarthy Steelers fallout, major quarterback injuries and unusually high quarterback turnover, the Rams' high-profile roster build followed by injuries and underperformance, and a crowded late-season playoff race. These are editorial summaries, not verified causal predictors. D.N.A. must independently verify each underlying event and measure its fantasy-relevant consequences before use.

## Acceptance criteria

- No leakage in point-in-time feature tests.
- Source and license provenance complete for every feature.
- Confounder-adjusted signal survives season-held-out evaluation.
- Incremental improvement over the existing specialist benchmark is statistically and practically meaningful.
- Calibration and decision-quality metrics do not materially regress.
- Reproducible report includes null results and failed hypotheses.
- Human-readable labels distinguish verified fact, sourced interpretation, hypothesis, anomaly, and validated predictive signal.

## Non-goals

- Do not claim the NFL is scripted or rigged without direct, independently corroborated evidence.
- Do not infer intent from correlation.
- Do not use unverified social-media rumors, unsupported motivational narratives, or betting-market movement alone as predictive evidence.
- Do not alter lineups or make provider writes from this research module.
