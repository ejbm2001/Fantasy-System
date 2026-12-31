# D.N.A. Five-Season Blind Backtest (2021–2025)

## Purpose and scope

Evaluate D.N.A. projection and ranking challengers across five completed NFL regular seasons. 2020 is used only to construct 2021 preseason priors. Each test season is an independent walk-forward experiment; all model and selector state resets at Week 1.

- Test seasons: 2021–2025; prior-only season: 2020.
- Source: versioned nflverse releases for weekly player statistics, team statistics, play-by-play, weekly rosters, schedules and player directory.
- Every downloaded input is represented in a SHA-256 manifest.
- Scoring: Return of the Masters Yahoo rules, including PPR, yardage milestones, long touchdowns, fumbles, kickers and team defense.
- 18 weekly slates per season; 90 total.
- 74,129 scored player/team-defense observations; 58,622 pooled RB/WR/TE FLEX observations.

## Walk-forward controls

1. Week 1 priors use only the immediately preceding season.
2. Later weeks learn only from earlier same-season results finalized by the forecast cutoff.
3. Each weekly ledger is locked before kickoff; actuals are joined after the ledger is created.
4. Each season resets model state; no later season informs an earlier one.
5. All compared models use the same candidate cohort within each season.
6. Pooled cross-season scoring uses season-qualified week keys to prevent player/week collisions.
7. Position point and ranking champions are selected separately. The champion's point selector uses prior finalized MAE; its ranking selector uses prior weekly top-12 hit rate.
8. The position champion's uncertainty radius uses the nearest-rank 80th percentile of prior absolute forecast errors, with at least 30 prior finalized observations. No target-week or future outcomes enter selection or calibration.

## Models and measures

- Preseason-only prior.
- Transparent rolling mean.
- D.N.A. adaptive shrinkage.
- D.N.A. position-calibrated challenger.
- D.N.A. position specialist, including conservative DEF treatment.
- D.N.A. position champion: separate walk-forward point and ranking selectors plus interval calibration.
- D.N.A. weighted meta-ensemble: equal-weight shrinkage toward prior skill weights.

Report MAE, RMSE, bias, interval coverage/width and top-12 ranking hit rate by QB, RB, WR, TE, K and DEF, plus pooled RB/WR/TE FLEX ranking. Pooled and annual scorecards are retained.

## Five-year findings

### Point accuracy

Lower MAE is better. The position-calibrated/specialist model remains the point-projection benchmark in every offensive position and FLEX; the conservative position specialist remains best for DEF.

| Position | Best point model | MAE |
|---|---|---:|
| QB | Calibrated / specialist | 5.190 |
| RB | Calibrated / specialist | 3.074 |
| WR | Calibrated / specialist | 3.027 |
| TE | Calibrated / specialist | 2.195 |
| K | Calibrated / specialist | 3.748 |
| DEF | Position specialist | 5.364 |
| FLEX | Calibrated / specialist | 2.829 |

The dynamic point/ranking champion did not beat the specialist on MAE in any position. Its MAE was higher by 0.198 QB, 0.063 RB, 0.068 WR, 0.056 TE, 0.016 K, 0.028 DEF and 0.064 FLEX points. The weighted meta-ensemble was also worse than the specialist across all groups. Neither is promoted to point projection.

### Ranking accuracy

The ranking winner is not always the point-projection winner.

| Position | Highest top-12 hit rate model | Hit rate |
|---|---|---:|
| QB | D.N.A. adaptive | 50.28% |
| RB | D.N.A. adaptive | 41.57% |
| WR | Position champion | 31.85% |
| TE | D.N.A. adaptive | 44.72% |
| K | Rolling mean / calibrated / specialist (tie) | 45.00% |
| DEF | D.N.A. adaptive | 45.46% |
| FLEX | Position champion | 25.37% |

The position champion improves WR top-12 hit rate from 30.74% to 31.85% versus the specialist, and FLEX from 25.19% to 25.37%. It does not lead the other positions. Retain distinct point and ranking scorecards; do not collapse them into one metric.

### Uncertainty intervals

The walk-forward 80% interval target substantially improves coverage compared with the base specialist ranges, but several positions remain below target and intervals are wider.

| Position | Champion coverage | Mean interval width (points) |
|---|---:|---:|
| QB | 81.3% | 21.68 |
| RB | 77.1% | 10.15 |
| WR | 78.2% | 10.69 |
| TE | 78.8% | 7.59 |
| K | 80.4% | 12.67 |
| DEF | 76.4% | 15.37 |
| FLEX | 78.1% | 9.75 |

Only QB and K reached or exceeded 80% pooled coverage. RB, WR, TE, DEF and FLEX require more calibration work and untouched holdout evidence. Wider ranges are not automatically better: coverage must be evaluated together with interval width and proper scoring rules.

## Decision

- Keep the calibrated/specialist position model as the point-projection benchmark.
- Keep adaptive ranking as a separate challenger for QB, RB, TE and DEF; use the position champion for WR/FLEX only as an experimental ranking signal.
- Keep the 80% interval calibrator experimental. Report interval width alongside coverage; do not treat the nominal target as guaranteed.
- Do not promote the weighted meta-ensemble.
- Continue to reserve future completed weeks and future seasons as untouched holdouts. Do not tune on those holdouts and then report them as independent validation.

## Known limitations

- Historical weekly roster snapshots do not publish exact capture timestamps; they are eligibility proxies, not exact pregame waiver/player-pool proof.
- Historical weekly results do not supply per-row finalization timestamps; kickoff + 6 hours is an explicit estimated finality time. Later stat corrections cannot be reconstructed as-of each decision.
- Timestamped historical injury reports, betting markets, weather, depth charts, snap/route/target usage and waiver availability are not included. Do not reconstruct them from current data or hindsight.
- A player absent from the weekly stat file but present in the roster candidate pool is assigned zero with an explicit inferred source label; this is not a verified official inactive.
- This evaluates transparent point projection and player ranking challengers, not the complete production D.N.A. ensemble, Yahoo matchup win-probability engine, roster-constrained lineup optimizer, transaction timing or actual league outcomes.
- A green workflow validates execution and tests; it does not prove predictive superiority, championship outcomes or superiority over every fantasy system.

## Run

```bash
python scripts/build_five_year_backtest_input.py --output artifacts/five-year-input.json
python scripts/run_five_year_backtest.py --input artifacts/five-year-input.json --output artifacts/five-year-report.json
```

Do not commit generated input or report files. Inspect the workflow artifact and retain the source manifest with every result.
