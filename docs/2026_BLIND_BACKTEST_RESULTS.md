# D.N.A. 2026 Blind Backtest — Results

**Run date:** 2026-12-30  
**Latest successful run:** [52865340125](https://github.com/ejbm2001/Fantasy-System/actions/runs/52865340125)  
**Development PR:** [#51](https://github.com/ejbm2001/Fantasy-System/pull/51)  
**Status:** Five baseline models plus two position-specific challengers replayed successfully. No model was promoted to production.

## Test scope

- 16 fully completed 2026 regular-season weeks.
- 13,295 finalized player/team-defense result rows.
- 13,295 recommendations per base model.
- 2025 statistics only for Week 1 preseason priors.
- Later weeks may use only earlier 2026 results finalized before that week's forecast cutoff.
- Return of the Masters scoring profile applied to QB, RB, WR, TE, K, DEF/ST and pooled RB/WR/TE FLEX.
- Nine public source datasets hashed in the machine-readable artifact.

This is a chronological simulation, not a reproduction of archived D.N.A. recommendations from the original 2026 dates. The candidate pool is reconstructed from historical weekly roster snapshots.

## Mean absolute error (fantasy points; lower is better)

| Position | Preseason only | Rolling mean | D.N.A. adaptive | Position calibrated | Position specialist | Meta ensemble | Position champion |
|---|---:|---:|---:|---:|---:|---:|---:|
| QB | 10.288 | 5.370 | 6.305 | **5.000** | **5.000** | 6.196 | 5.193 |
| RB | 5.315 | 3.200 | 3.589 | **3.064** | **3.064** | 3.537 | 3.129 |
| WR | 4.736 | 3.008 | 3.318 | **2.890** | **2.890** | 3.289 | 2.946 |
| TE | 4.449 | 2.484 | 2.880 | **2.324** | **2.324** | 2.803 | 2.396 |
| K | 4.442 | 3.874 | 3.944 | **3.855** | **3.855** | 3.951 | 3.858 |
| DEF | 5.045 | 5.229 | 5.137 | 5.229 | **5.022** | 5.070 | 5.030 |
| FLEX | 4.822 | 2.924 | 3.279 | **2.790** | **2.790** | 3.231 | 2.853 |

The position-specialist model remains the best point estimator in every position group. The walk-forward point champion is close but does not beat it in aggregate. The weighted meta-ensemble is materially worse on MAE and should not be promoted as the point-projection model.

## Weekly top-12 ranking hit rate

| Position | Preseason only | Rolling mean | D.N.A. adaptive | Position calibrated | Position specialist | Meta ensemble | Position champion |
|---|---:|---:|---:|---:|---:|---:|---:|
| QB | 42.7% | **51.6%** | 51.0% | **51.6%** | **51.6%** | 50.0% | 51.0% |
| RB | 35.9% | **48.4%** | 46.4% | **48.4%** | **48.4%** | **48.4%** | 47.9% |
| WR | 33.3% | 34.4% | **38.0%** | 34.4% | 34.4% | 35.9% | 37.0% |
| TE | 41.7% | **43.2%** | 41.7% | **43.2%** | **43.2%** | 41.1% | 41.7% |
| K | 40.6% | **42.7%** | **42.7%** | **42.7%** | **42.7%** | **42.7%** | 41.1% |
| DEF | 41.7% | 45.8% | **46.4%** | 45.8% | 45.8% | 45.8% | 45.3% |
| FLEX | 26.6% | 25.0% | **27.1%** | 25.0% | 25.0% | **27.1%** | 24.5% |

MAE and ranking hit rate measure different things. The adaptive model retains the strongest ranking result for WR, DEF and FLEX in this replay. The position champion improves WR ranking over the calibrated/specialist models, but it does not beat the adaptive model. Neither challenger wins consistently across all positions.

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

## Position-by-position findings and next improvements

- **QB:** Calibrated/specialist projections remain best on MAE and top-12 ranking. Next, separate passing/rushing opportunity, pressure/sack risk, receiver availability, pace, weather and custom passing bonuses.
- **RB:** Calibrated/specialist point estimates remain best. Add snap share, routes, targets, early-/passing-down role, red-zone/goal-line share, offensive-line availability, committee probability and injury cascades.
- **WR:** Calibrated/specialist point estimates lead MAE; adaptive rankings lead top-12 hit rate. Add route participation, targets per route, first-read share, air yards, red-zone targets, QB status and coverage matchup.
- **TE:** Calibrated/specialist remain best on both metrics. Add route participation, inline/blocking rate, alignment, target share, red-zone usage and opponent coverage.
- **K:** Calibrated/specialist remain best on MAE; the ranking models are effectively tied. Add team drive success, implied points, kick distance mix, wind, roof/stadium, and coaching fourth-down behavior.
- **DEF/ST:** Conservative specialist update is best on MAE, while adaptive ranking is best on top-12 hit rate. Add pressure/sack conversion, opponent pressure allowed, QB turnover risk, OL health, game pace/script, implied points and special-teams factors. Keep the volatile negative tail and scoring cliffs explicit.
- **FLEX:** Specialist/calibrated remain best on point MAE, while adaptive ranks lead top-12 hit rate. FLEX still needs a legal roster-constrained optimizer using replacement level, starters, bench, opponent, remaining games, and matchup win probability.

The complete feature plan and promotion criteria are in [POSITION_MODEL_IMPROVEMENT_PLAN.md](POSITION_MODEL_IMPROVEMENT_PLAN.md).

## Walk-forward uncertainty calibration

The position-champion challenger now calibrates its forecast ranges from the nearest-rank 80th percentile of absolute forecast errors observed in earlier finalized weeks. Calibration requires at least 30 prior results per position; before that threshold, it preserves the model's original range. The 80% target is not a guarantee of future coverage and must be checked on untouched weeks.

| Position | Observed interval coverage | Mean interval width (points) |
|---|---:|---:|
| QB | 79.3% | 19.93 |
| RB | 79.5% | 11.56 |
| WR | 75.1% | 8.77 |
| TE | 82.0% | 9.53 |
| K | 79.5% | 13.12 |
| DEF | 75.8% | 14.89 |
| FLEX | 78.1% | 9.74 |

The position-champion ranges now approach the 80% historical target across all groups. QB and DEF ranges are wide, reflecting their larger forecast errors. WR and DEF remain below target and need more untouched holdout observations. FLEX coverage is now measured on the same pooled RB/WR/TE player cohort.

In the final evaluated week (Week 16), the walk-forward point selector chose the calibrated model for QB, RB, WR, TE and K, and the position specialist for DEF. The ranking selector chose the adaptive ranking for WR and the position-specialist ranking for the other five positions. These are experimental per-week choices, not a permanent production promotion.

The weighted meta-ensemble's intervals remain poorly calibrated in this replay and its point MAE remains worse than the specialist/champion approach. Do not promote it.

## Paired week-cluster bootstrap — latest rerun

**Latest expanded replay:** [52869417974](https://github.com/ejbm2001/Fantasy-System/actions/runs/52869417974)  
**Method:** 4,000 deterministic bootstrap resamples of complete weeks, with each challenger compared against the position-specialist model on the exact intersection of eligible players and finalized results. Sixteen weekly slates were available for each position.

### Point-error differences versus the specialist

Values are candidate MAE minus specialist MAE. Positive values mean the candidate was worse. The intervals are descriptive 95% week-cluster bootstrap percentile intervals, not guarantees of future performance.

| Position | Walk-forward champion delta MAE | 95% interval | Weighted meta-ensemble delta MAE | 95% interval |
|---|---:|---:|---:|---:|
| QB | +0.186 | [0.000, 0.557] | +1.206 | [1.009, 1.360] |
| RB | +0.064 | [0.000, 0.191] | +0.475 | [0.390, 0.543] |
| WR | +0.055 | [0.000, 0.164] | +0.405 | [0.342, 0.443] |
| TE | +0.070 | [0.000, 0.211] | +0.485 | [0.407, 0.538] |
| K | +0.003 | [0.000, 0.008] | +0.095 | [0.042, 0.143] |
| DEF | +0.009 | [-0.029, 0.047] | +0.049 | [0.002, 0.094] |
| FLEX | +0.061 | [0.000, 0.184] | +0.446 | [0.378, 0.493] |

The specialist remains the point-estimation choice. The champion selector is close, but did not show an MAE improvement in any position; DEF's interval crosses zero, so the tiny observed difference is inconclusive. The weighted meta-ensemble is consistently worse, with positive intervals across all seven groups. Keep it out of the point-projection path.

The calibrated baseline matched the specialist point MAE on QB/RB/WR/TE/K/FLEX in this replay, while its DEF error was worse. That supports keeping the simpler specialist route rather than adding an ensemble layer without measurable benefit.

### Ranking differences versus the specialist

The champion selector's top-12 hit-rate changes were small. WR showed the clearest positive change (+2.60 percentage points; interval approximately 0.00 to +5.73 points), while the other positions were flat or mixed. The meta-ensemble did not produce a reliable ranking improvement; its FLEX top-12 result was worse by about 2.08 percentage points with a non-negative interval.

This supports a separate ranking signal rather than combining rank and point accuracy into one score. Retain adaptive ranking as a challenger where it has demonstrated value, but continue to validate on untouched weeks.

### Interpretation and decision

- Do not promote the meta-ensemble.
- Keep the position-specialist model as the point-estimation benchmark.
- Keep point projection, player ranking, and interval calibration as separate outputs.
- Treat the position champion as an experimental challenger, not a permanent selector.
- Continue to collect out-of-time holdout weeks before considering model changes.

The bootstrap resamples only 16 historical weeks, so its intervals are exploratory. The bootstrap fraction with a lower error is not a probability that a model will outperform in future seasons. These results do not validate missing historical injury, weather, depth-chart, market or waiver features.

## What was learned

1. Current-season rolling performance is much more informative than a preseason prior alone for offensive positions.
2. Position-level bias correction reduces systematic overprojection and improves MAE for QB/RB/WR/TE/K/FLEX.
3. DEF/ST needs a separate, more conservative update because its weekly scoring is volatile.
4. Ranking quality and point accuracy can disagree. D.N.A. should keep separate point and ranking signals.
5. The weighted meta-ensemble did not beat the specialist point model; the position champion also did not beat it overall. Both remain challengers.
6. Do not promote a model from retrospective fit alone. Keep Weeks 17+ and future seasons as untouched holdouts.

## Important limitations

- The 2026 season is not complete. Only fully completed Weeks 1–16 were scored; incomplete/future weeks were excluded.
- nflverse weekly roster snapshots do not provide exact per-row capture timestamps. They are an eligibility proxy, not proof of the precise player pool known at the cutoff.
- The public 2026 injury release does not expose a per-row modification timestamp, so injury statuses were excluded from pregame features rather than risk hindsight leakage.
- nflverse result releases do not provide per-row publication/finality timestamps. The replay uses kickoff + 6 hours as an explicitly estimated result-finality time. This is not a verified feed publication timestamp.
- Historical betting-market, weather, full depth-chart, waiver-availability and opponent-roster snapshots are not included.
- This evaluates reproducible baseline models and experimental challengers, not the full production intelligence ensemble, lineup optimizer, or matchup win-probability engine.

## Artifacts

The latest successful GitHub Actions run [52869417974](https://github.com/ejbm2001/Fantasy-System/actions/runs/52869417974) uploaded dna-2026-blind-backtest-meta-ensemble, containing:
- 2026-blind-input.json: source hashes, weekly player pools, preseason priors and actual results.
- 2026-blind-report.json: immutable base-model ledgers, weekly scorecards and aggregate comparisons.
- 2026-meta-ensemble-report.json: meta-ensemble and position-champion ledgers, model choices, and scorecards.

The artifact is retained for 90 days. Future completed weeks should be appended and scored as chronological holdout evidence; do not retune on them and report them as untouched.
