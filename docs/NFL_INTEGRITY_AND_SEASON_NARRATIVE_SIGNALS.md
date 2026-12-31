# NFL Game Integrity, Anomaly Detection & Season Narrative Signals

## Status

**Permanent research track; initial feature helper implemented, not integrated into projections or validated for predictive use.** The helper in `dna/season_context_signals.py` emits leakage-guarded playcaller continuity features. Tests are authored in `tests/test_season_context_signals.py`. It is experimental context only.

This track does not assert that NFL games are fixed or that media storylines predict outcomes.

## Historical evidence and what it supports

- A 2019 peer-reviewed cross-league study estimated NFL coaching changes were associated with approximately 0.5–1.2 additional team wins per season over the first five seasons. This is a team-level association, not proof that a coaching-change narrative predicts an individual player's fantasy output. The estimate requires replication and careful treatment of team selection/regression to the mean.
- Historical fantasy analysis reports substantial variation after coaching changes, including both gains and losses. This supports measuring role and scheme changes rather than applying a universal positive multiplier.
- Research on NFL play-calling tendencies reports prior-season tendencies were more useful when the same playcaller returned and less reliable after a playcaller change. This supports a conservative continuity feature and withholding old-team tendencies when a new playcaller arrives.
- These findings justify testing measurable coaching/usage signals. They do **not** validate broad media storylines, motivation narratives, or integrity anomalies as predictive inputs.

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
   - Track objectively verifiable season arcs: coaching changes, quarterback transitions, comeback campaigns, roster rebuilds, playoff pressure, contract situations, and major injuries.
   - Store narrative claims with source, timestamp, confidence, and a distinction between fact, interpretation, and speculation.
   - Convert narratives into candidate measurable mechanisms only: snap share, route participation, target/carry share, pace, fourth-down aggressiveness, usage, depth-chart changes, player availability, and coaching tendencies.

## Implemented helper

`build_playcaller_context_features`:
- Reuses previous-season tendencies only when the playcaller identity is unchanged.
- Suppresses old-team tendency transfer when the playcaller changes.
- Requires timezone-aware observation timestamps at or before the forecast cutoff.
- Emits tendency deltas only when both observations are eligible and values are finite numeric values.
- Labels all output `experimental_context_only`; it does not modify projections.

The helper is not yet connected to a production feature materializer or position model. Upstream data must provide canonical caller IDs, team-season tendency values, source provenance, and observation timestamps. This separation is intentional until the data is available point-in-time.\n\nA paired evaluation utility now exists in `dna/position_signal_evaluation.py`. It compares a candidate ledger against the incumbent on identical finalized player-week outcomes and reports QB, RB, WR, TE, K, DEF and pooled FLEX separately. It includes MAE, RMSE, top-K hit rate, interval coverage/width, matched sample counts, and a paired whole-week bootstrap interval for the MAE difference. The evaluator reports evidence only and never promotes a model. Its unit tests are included in the 2016-2026 workflow's preflight checks.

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

## Research and validation pipeline

1. Ingest raw event, play-by-play, penalty, participation, injury, depth-chart, roster, weather, market, and public integrity data with provenance.
2. Build point-in-time snapshots and canonical team/player/referee identities.
3. Generate descriptive anomaly reports with expected-value baselines and uncertainty.
4. Run confounder-adjusted, leakage-safe tests and negative controls.
5. Produce a candidate-signal ledger: hypothesis, evidence, sample, effect size, uncertainty, holdout result, failure modes, and promotion status.
6. Keep candidate signals in shadow/challenger mode until they pass the promotion gate.
7. If validated, feed only supported measurable features into the appropriate position or matchup engine and retain a full audit trail.

## Position-specific hypotheses and required measurements\n\n| Position | Candidate context mechanisms | Primary measurements |\n|---|---|---|\n| QB | Playcaller continuity, pace, pass rate, designed rush share, pressure/sack exposure, injury-driven receiver availability | MAE/RMSE, passing/rushing component error, top-12 hit rate, interval calibration |\n| RB | Carry/target share, route participation, goal-line role, offensive-line availability, committee changes, opponent run tendency | MAE/RMSE, top-12 and top-24 hit rate, role/opportunity calibration |\n| WR | Route participation, target share, air-yard share, slot/wide role, quarterback continuity, coverage matchup | MAE/RMSE, top-12/top-24 hit rate, target/yardage distribution calibration |\n| TE | Route participation, pass-blocking vs receiving role, target share, red-zone usage, QB/playcaller continuity | MAE/RMSE, top-12 hit rate, target and TD calibration |\n| K | Team scoring expectation, drive success, attempt distance, weather forecast available before cutoff, coach fourth-down behavior | MAE/RMSE, FG/PAT attempt and make calibration, scoring-tail calibration |\n| DEF/ST | Opponent dropbacks, sack/pressure opportunity, QB turnover propensity, team pressure, opponent scoring environment, return/block opportunities | MAE/RMSE, top-12 hit rate, defensive event calibration, tail-risk calibration |\n| FLEX | Joint RB/WR/TE opportunity and scoring distributions, roster eligibility and positional replacement value | Pooled RB/WR/TE MAE/RMSE, top-12 hit rate, roster-constrained lineup regret when exact league data exists |\n\nThese are hypotheses, not admitted predictors. Each feature must be independently ablated within its position, use matched player-week cohorts, and be tested across season-held-out folds. A pooled FLEX gain cannot mask a loss at an individual position.\n\n## Acceptance criteria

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
