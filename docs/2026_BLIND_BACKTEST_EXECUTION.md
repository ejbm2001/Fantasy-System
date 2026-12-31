# D.N.A. 2026 Blind Backtest — Execution Runbook

## Implemented in the development branch

- `dna/blind_backtest.py`: point-in-time feature filtering, immutable pregame locks, final-result scoring, six position scorecards, prior-week-only learning, a preseason-shrunk adaptive model, and prediction-interval coverage/width diagnostics.
- `scripts/build_2026_backtest_input.py`: downloads versioned public nflverse data, hashes every input, builds 2025-only preseason priors, derives 2026 actual scores, and constructs weekly pregame player pools.
- `scripts/run_blind_backtest.py`: compares five chronological models: preseason-only, transparent rolling mean, D.N.A. adaptive shrinkage, position-bias calibration, and a D/ST-specialist challenger with more conservative preseason shrinkage.
- `tests/test_blind_backtest.py`: anti-leakage, immutability, finality-cutoff, six-position coverage, and adaptive-learning tests.
- `.github/workflows/backtest-2026.yml`: runs the data acquisition and replay and uploads the immutable input, model ledgers, and scorecards as a workflow artifact.

## Exact scoring profile

The replay uses the saved Return of the Masters scoring profile (Yahoo league 131831):

- QB: 1 point per 25 passing yards; +6 passing TD; −2 interception; +5 at 320 passing yards; +2 per 40+ passing TD.
- Rushing: 1 point per 10 yards; +6 TD; +5 at 180 yards; +2 per 40+ rushing TD.
- Receiving: 1 point per reception; 1 point per 10 receiving yards; +6 TD; +5 at 180 yards; +2 per 40+ receiving TD.
- Other offense: +6 return TD; +2 two-point conversion; −2 every fumble lost; +6 offensive fumble-recovery TD.
- K: FG 0–39 yards +3, 40–49 +4, 50+ +5; made PAT +1; missed PAT −1.
- DEF/ST: sacks, interceptions, fumble recoveries, safeties and blocked kicks +2 each; defensive/ST TD +6; extra-point return +2. Points allowed: 0 +15; 1–6 +7; 7–13 +4; 14–20 +1; 21–27 0; 28–34 −1; 35+ −5.

The 40+ TD bonuses are derived from play-by-play, not inferred from long-play yardage totals. K and DEF/ST use their own stat calculations; the nflverse offensive fantasy-points field is not treated as a K or DEF/ST score.

## Walk-forward design

1. Week 1 player priors are computed from 2025 statistics only. No 2026 performance is used to build the preseason prior.
2. Each week's candidate pool comes from the corresponding 2026 weekly roster snapshot and excludes explicit inactive/reserve statuses. The published 2026 injury release has no per-row modification timestamp, so its statuses are not treated as pregame evidence.
3. The forecast cutoff is 24 hours before the earliest scheduled kickoff of that week. Each player/team forecast must also precede that player's/team's kickoff.
4. Later weeks may use only earlier-week results whose estimated finality timestamp precedes the forecast cutoff.
5. The models are compared on the same forecast/player cohorts:
   - `preseason_only`: frozen 2025-derived prior.
   - `rolling_mean`: preseason prior plus the mean of earlier 2026 results.
   - `dna_adaptive`: preseason shrinkage plus season and recent-form weighting.
   - `dna_calibrated`: rolling mean plus a conservative, position-specific bias correction learned from the model's own earlier forecast errors, gated by a minimum sample count.
   - `dna_position_specialist`: uses the calibrated model for QB/RB/WR/TE/K and a higher-preseason-weight trend model for DEF/ST.
6. The report compares MAE, RMSE, bias, prediction-interval coverage, mean interval width and weekly top-12 ranking hit rate for QB, RB, WR, TE, K and DEF, plus a pooled RB/WR/TE FLEX scorecard. FLEX is a player-pool ranking, not a roster-constrained lineup optimizer.
7. Meta-ensemble specialist ranks are calculated within each position. Point and ranking champion selectors require every candidate model to clear the same minimum sample gate; otherwise they fall back to the established specialist/adaptive models.

## Important data limitations

- nflverse publishes week-level roster snapshots but not exact per-row capture timestamps. They are an eligibility proxy, not proof of the exact player pool known at the forecast cutoff.
- The current public nflverse player/team stat releases do not publish per-row result-finalization timestamps. The builder records kickoff + 6 hours as an explicit *estimated* finality time. This is not a verified data-feed publication timestamp and later scoring corrections cannot be reconstructed from the current file alone.
- The public 2026 injury release does not expose a per-row modification timestamp in its published schema, so injury report statuses are excluded from this blind replay rather than risk using post-cutoff information.
- Only complete regular-season weeks are included. Future or partially completed weeks are excluded.
- The model is a reproducible adaptive baseline, not the full D.N.A. production ensemble. It does not yet include timestamped historical betting-market, weather, full depth-chart, waiver availability, or league-specific opponent roster snapshots.
- Position-champion prediction intervals now use the nearest-rank 80th percentile of absolute forecast errors from earlier finalized weeks, with a 30-result minimum and the original model interval as the small-sample fallback. This is a walk-forward calibration target, not a guarantee of 80% future coverage; held-out future weeks must verify actual coverage and interval width. Other model intervals remain descriptive and uncalibrated.
- Player-level scorecards do not prove lineup win probability, waiver value, trade value, or matchup decision value. Those require historical league roster/opponent snapshots and the production decision engine.

## Run locally

After installing project dependencies:

```bash
python scripts/build_2026_backtest_input.py --output artifacts/2026-blind-input.json
python scripts/run_blind_backtest.py --input artifacts/2026-blind-input.json --output artifacts/2026-blind-report.json
```

The GitHub Actions workflow runs the same commands and uploads the input, immutable ledgers, and report. Do not commit downloaded data or generated artifacts to the repository.

## Interpretation rule

A lower MAE/RMSE and higher top-12 hit rate than the preseason-only baseline indicate improvement for that position on the tested weeks. The calibrated challenger is evaluated only with earlier-week errors; the D/ST specialist is exploratory and later weeks must serve as the holdout for whether its extra preseason weighting helps. A green test suite validates code contracts, not predictive accuracy. The report must retain the source hashes, sample sizes, coverage gaps, and estimated-finality caveat. No accuracy claim is permitted until the workflow has completed successfully and its artifact has been inspected.
