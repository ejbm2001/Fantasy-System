# D.N.A. Position Intelligence Improvement Plan

## Promotion rule

Keep the existing calibrated position-specialist model as the point-projection benchmark. Keep the adaptive model as a separate ranking challenger where its top-12 results are stronger. The new meta-ensemble and point/ranking champion selectors are experimental until they improve on untouched future weeks. Never promote a model from retrospective fit alone.

Every feature must carry a source, observed timestamp, ingestion timestamp, entity identity, and scoring/league scope. A feature is eligible only when it was actually available before the recommendation cutoff. Missing evidence stays unknown; it is not replaced with a guessed value.

## Position-specific upgrades

| Position | Features that should drive the model | Main failure modes to control |
|---|---|---|
| QB | Dropbacks, pass attempts, designed rushes, scrambles, pressure and sack rate, time to throw, red-zone opportunities, team pace, pass rate over expectation, receiver availability, offensive-line availability, opponent coverage/pressure, weather, game total and spread. Model passing and rushing separately before applying league scoring. | Turnover spikes, small-sample rushing spikes, pressure/OL injuries, receiver absences, weather, game-script shifts, and custom bonuses for yardage and long touchdowns. |
| RB | Snap share, route participation, carries, targets, routes, early-down and passing-down roles, red-zone touches, goal-line share, explosive runs, yards after contact, offensive-line health, backfield competition, teammate injuries, opponent front-seven strength, and expected script. | Committee ambiguity, short-lived injury replacement roles, touchdown dependence, receiving-workload changes, and confusing a nominal starter label with a reliable workload. |
| WR | Route participation, target share, targets per route, first-read share, air yards, average depth of target, red-zone/end-zone targets, separation where reliably sourced, slot/wide alignment, coverage matchup, QB quality and availability, pace, and pass-rate expectation. | Low route counts, target volatility, cornerback shadow assumptions, QB changes, weather, and big-play dependence. |
| TE | Routes per dropback, route participation, target share, targets per route, inline versus slot/wide alignment, pass-block rate, red-zone/end-zone targets, personnel usage, QB availability, and opponent coverage against tight ends. | Mistaking snap share for receiving opportunity, blocking-heavy roles, low-volume touchdown dependence, and small-sample spikes. |
| K | Team drive success, red-zone conversion, field-goal attempt rate, implied team points, expected plays and possessions, opponent defensive resistance, kick distance distribution, stadium/altitude, roof status, wind speed and direction, precipitation, and coaching fourth-down behavior. | Treating recent makes as predictive, ignoring wind/roof/stadium, and failing to model missed kicks and distance-specific scoring. |
| DEF/ST | Pressure rate, sack conversion, blitz and coverage performance, opponent pressure allowed, QB sack/turnover rates, offensive-line availability, pass/run tendencies, pace, implied points allowed, opponent pass volume, return-unit strength, special-teams injuries, and defensive scoring rules. Use a distribution with a realistic negative tail and ceiling, not only a mean. | Extreme week-to-week variance, opponent quality, defensive touchdowns, points-allowed cliffs, and overreacting to one high-scoring defensive week. |

## Cross-position decision intelligence

1. **Scoring compiler:** Convert each league's exact scoring settings into position-aware point functions, including bonuses, negative scoring, return scores, fractional scoring, and D/ST points-allowed tiers. Validate the compiler against provider examples and historical box scores.
2. **Role and opportunity layer:** Estimate workload distributions, not just point averages. Use snap/route/touch shares, red-zone usage, depth-chart changes, injury cascades, and role probabilities.
3. **Opponent and game-state layer:** Model pace, team totals, spread, implied scoring, offensive/defensive matchups, likely scripts, weather, travel/rest, and late-season motivation. Keep market data contextual rather than treating betting lines as player projections.
4. **Availability and transaction layer:** Verify exact league availability, roster eligibility, status, kickoff, waiver deadlines, acquisition cost, and opponent access. Preserve useful roster assets and delay drops until the latest safe point when a rival could use the player.
5. **Lineup optimizer:** Optimize the actual legal roster slots and bench constraints. FLEX must compare RB/WR/TE in the same replacement-level pool, but the final decision must account for the user's starters, bench, opponent, remaining games, and roster construction.
6. **Decision-value layer:** Optimize matchup win probability and expected decision value, not simply the highest projected points. Support conservative, balanced, and aggressive strategies based on the user's matchup state and risk tolerance.
7. **Uncertainty and calibration:** Track P10/P50/P90, interval coverage, calibration by position and role, and uncertainty due to missing evidence. Calibrate team win probabilities separately from player head-to-head probabilities.
8. **Prediction proof:** Lock every forecast before kickoff. Score only final results. Maintain immutable source snapshots, model version, feature values, explanation, confidence, and later outcome. Track MAE, RMSE, bias, rank correlation, top-k hit rate, interval coverage, Brier score, and decision regret.
9. **Drift and ablation:** Test feature groups independently and together. Measure whether injury, weather, market, usage, and matchup signals improve out-of-time performance. Disable features that fail ablation or freshness checks.
10. **Safety and audit:** Enforce exact league/team identity, account isolation, timestamp freshness, canonical player identity, evidence conflict reporting, human override, and no provider writes without explicit user action.

## What this replay can and cannot prove

The 2026 blind replay uses historical fantasy points and a weekly roster-snapshot eligibility proxy. It does not have timestamped historical injury, depth-chart, weather, odds, snap/route/target, or waiver snapshots for every pregame cutoff. Those signals must not be reconstructed from hindsight and presented as if they were known. The full position feature plan above is therefore an implementation target, not a claim that every feature is already live or validated.

## Acceptance criteria before promotion

- Same exact eligible player pool and scoring settings for all compared models.
- Chronological walk-forward evaluation with all features cut off at recommendation time.
- At least one untouched future holdout block, never used for tuning.
- Improvement in the target metric without material regression in another critical metric.
- Position-specific scorecards and minimum sample gates.
- Confidence interval coverage and calibration checks, not only MAE.
- Reproducible source manifest, immutable prediction ledger, automated tests, and a reviewable model-change record.
- No production champion change until the evidence supports it.
