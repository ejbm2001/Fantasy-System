# D.N.A. 2026 Blind Backtest — Results

**Run date:** 2026-12-30  
**GitHub Actions run:** [52862451457](https://github.com/ejbm2001/Fantasy-System/actions/runs/52862451457)  
**Development PR:** [#51](https://github.com/ejbm2001/Fantasy-System/pull/51)  
**Status:** Five-model walk-forward replay completed successfully.

## Test scope

- 16 fully completed 2026 regular-season weeks.
- 13,295 finalized player/team-defense result rows.
- 13,295 recommendations per model.
- 2025 statistics only for Week 1 preseason priors.
- Later weeks may use only earlier 2026 results finalized before that week's forecast cutoff.
- Return of the Masters scoring profile applied to QB, RB, WR, TE, K, DEF/ST and pooled RB/WR/TE FLEX.
- Nine public source datasets hashed in the machine-readable artifact.

This is a chronological simulation, not a reproduction of archived D.N.A. predictions from the original 2026 dates. The candidate pool is reconstructed from historical weekly roster snapshots.

## Mean absolute error (fantasy points; lower is better)

| Position | Preseason only | Rolling mean | D.N.A. adaptive | Position calibrated | Position specialist |
|---|---:|---:|---:|---:|---:|
| QB | 10.288 | 5.370 | 6.305 | **5.000** | **5.000** |
| RB | 5.315 | 3.200 | 3.589 | **3.064** | **3.064** |
| WR | 4.736 | 3.008 | 3.318 | **2.890** | **2.890** |
| TE | 4.449 | 2.484 | 2.880 | **2.324** | **2.324** |
| K | 4.442 | 3.874 | 3.944 | **3.855** | **3.855** |
| DEF | 5.045 | 5.229 | 5.137 | 5.229 | **5.022** |
| FLEX | 4.822 | 2.924 | 3.279 | **2.790** | **2.790** |

The position-specialist model achieved the lowest MAE in every position group, although the DEF improvement over preseason-only is small (5.045 to 5.022).

## Weekly top-12 ranking hit rate

| Position | Preseason only | Rolling mean | D.N.A. adaptive | Position calibrated | Position specialist |
|---|---:|---:|---:|---:|---:|
| QB | 42.7% | **51.6%** | 51.0% | **51.6%** | **51.6%** |
| RB | 35.9% | **48.4%** | 46.4% | **48.4%** | **48.4%** |
| WR | 33.3% | 34.4% | **38.0%** | 34.4% | 34.4% |
| TE | 41.7% | **43.2%** | 41.7% | **43.2%** | **43.2%** |
| K | 40.6% | 42.7% | 42.7% | 42.7% | 42.7% |
| DEF | 41.7% | 45.8% | **46.4%** | 45.8% | 45.8% |
| FLEX | 26.6% | 25.0% | **27.1%** | 25.0% | 25.0% |

MAE and ranking hit rate measure different things. The position-specialist model is the best point estimator overall; the adaptive model retains a ranking advantage for WR, DEF and FLEX in this replay. D.N.A. should preserve both signals rather than treating one metric as the whole decision.

## Sample sizes

| Position | Player-week samples |
|---|---:|
| QB | 1,685 |
| RB | 2,934 |
| WR | 4,855 |
| TE | 2,769 |
| K | 571 |
| DEF | 480 |
| FLEX | 10,559 |

FLEX is a pooled RB/WR/TE player ranking, not a roster-constrained lineup optimizer.

## What was learned

1. Current-season rolling performance is much more informative than a preseason prior alone for offensive positions.
2. Position-level bias correction reduces systematic overprojection and improves MAE for QB/RB/WR/TE/K/FLEX.
3. DEF/ST needs a separate, more conservative update because its weekly scoring is volatile. The position-specialist challenger narrowly beats the preseason DEF prior on MAE.
4. Ranking quality and point accuracy can disagree. Adaptive rankings were better for WR, DEF and FLEX even when their MAE was worse.
5. Original forecast rows remain immutable; later actuals are used only by subsequent weeks.

## Important limitations

- The 2026 season is not complete. Only fully completed Weeks 1–16 were scored; incomplete/future weeks were excluded.
- nflverse weekly roster snapshots do not provide exact per-row capture timestamps. They are an eligibility proxy, not proof of the precise player pool known at the cutoff.
- The public 2026 injury release does not expose a per-row modification timestamp, so injury statuses were excluded from pregame features rather than risk hindsight leakage.
- nflverse result releases do not provide per-row publication/finality timestamps. The replay uses kickoff + 6 hours as an explicitly estimated result-finality time. This is not a verified feed publication timestamp.
- Historical betting-market, weather, full depth-chart, waiver-availability and opponent-roster snapshots are not included.
- This evaluates a reproducible D.N.A. baseline and challengers, not the full production intelligence ensemble, lineup optimizer, or matchup win-probability engine.

## Artifacts

The GitHub Actions artifact `dna-2026-blind-backtest` contains:
- `2026-blind-input.json`: source hashes, weekly player pools, preseason priors and actual results.
- `2026-blind-report.json`: immutable model ledgers, weekly scorecards and aggregate comparisons.

The artifact is retained by GitHub Actions for 90 days. Future completed weeks should be appended and scored as chronological holdout evidence; do not retune on them and report them as untouched.
