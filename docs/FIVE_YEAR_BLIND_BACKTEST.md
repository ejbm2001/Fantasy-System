# D.N.A. Five-Season Blind Backtest (2021-2025)

## Purpose

Evaluate whether the D.N.A. projection/ranking challengers improve consistently across five completed NFL regular seasons, not merely on one season. 2020 data is used only to construct 2021 preseason priors. Each season is a separate walk-forward experiment whose learning state resets at Week 1.

## Seasons and data

- Test seasons: 2021, 2022, 2023, 2024 and 2025.
- Prior-only season: 2020.
- Source: versioned nflverse releases for weekly player statistics, team statistics, play-by-play, weekly rosters, schedules and player directory.
- Every downloaded input is represented in a SHA-256 manifest.
- Fantasy scoring: the saved Return of the Masters Yahoo league 131831 rules, including yardage milestones, long touchdowns, PPR, fumbles, kickers and team defense.

## Walk-forward controls

1. The first week of season Y uses season Y-1 player and team data only.
2. Later weeks may learn only from earlier same-season results that pass the existing finality cutoff.
3. Each weekly recommendation ledger is locked before player kickoff.
4. Actuals are joined only after the pregame ledger is created.
5. Annual model states are reset; no future season informs an earlier season.
6. All models use identical candidate cohorts within a season.
7. Pooled cross-season metrics use season-qualified week keys to prevent a player/week collision across years.

## Comparators and measures

- Preseason-only prior.
- Transparent rolling mean.
- D.N.A. adaptive shrinkage.
- D.N.A. position-calibrated challenger.
- D.N.A. position specialist (including conservative DEF treatment).

Report MAE, RMSE, bias, interval coverage/width and top-12 ranking hit rate by QB, RB, WR, TE, K and DEF, plus pooled RB/WR/TE FLEX ranking. Report annual and pooled results, MAE deltas against preseason-only, and the number of seasons in which each challenger improves on baseline.

## Known limits (must remain visible)

- Historical weekly roster snapshots do not publish exact capture timestamps; they are eligibility proxies, not exact pregame waiver/player-pool proof.
- nflverse historical weekly results do not supply per-row finalization timestamps in this input; kickoff + 6 hours is an explicit estimated finality time. Later stat corrections cannot be reconstructed as-of each historical decision.
- Timestamped historical injury reports, betting markets, weather, depth charts and waiver availability are not included. Do not reconstruct them from current data or hindsight.
- A player absent from the weekly stat file but present in the roster candidate pool is assigned zero with an explicit inferred source label; this proxy requires review and is not a verified official inactive.
- This tests transparent point projection and ranking challengers, not the complete production D.N.A. ensemble, Yahoo matchup win-probability engine, roster-constrained lineup optimizer, transaction timing or actual league outcomes.
- A green workflow validates execution and tests; it does not itself prove predictive superiority.

## Run

\`\`\`bash
python scripts/build_five_year_backtest_input.py --output artifacts/five-year-input.json
python scripts/run_five_year_backtest.py --input artifacts/five-year-input.json --output artifacts/five-year-report.json
\`\`\`

Do not commit generated input or report files. Inspect the workflow artifact and retain the source manifest with every result.
