# D.N.A. 2016-2026 walk-forward backtest findings

## Run provenance and scope

The corrected chronological workflow completed successfully on 2026-12-31. It evaluated ten completed regular seasons (2016-2025) plus the 16 completed 2026 regular-season weeks available in the source snapshot. The 2015 season was prior-only input. The replay produced 144,822 position-specific player-week records across QB, RB, WR, TE, K and DEF. It separately scored 113,569 pooled RB/WR/TE FLEX player-week records; FLEX overlaps those position cohorts and must not be added to the distinct-player total.

The replay used the Return of the Masters scoring profile. The source manifest and point-in-time proxy audit are retained in the workflow artifact. The corrected historical franchise aliases restored Oakland Raiders and San Diego/Los Angeles Chargers defense mapping; missing defense outcomes were not imputed as zero.

## Pooled point-projection results

The position-specialist challenger reduced mean absolute error (MAE) versus the preseason-only baseline as follows:

| Position | Baseline MAE | Specialist MAE | MAE change |
|---|---:|---:|---:|
| QB | 11.953 | 5.331 | -6.622 |
| RB | 5.462 | 3.315 | -2.147 |
| WR | 5.327 | 3.241 | -2.086 |
| TE | 4.120 | 2.382 | -1.738 |
| K | 4.467 | 3.707 | -0.760 |
| DEF | 5.542 | 5.460 | -0.082 |
| FLEX | 5.059 | 3.046 | -2.012 |

The specialist beat the preseason baseline in all 11 season slices for QB, RB, WR, TE, K and FLEX, and in 10 of 11 season slices for DEF. Its pooled 80%-interval coverage was only 52.8% QB, 59.1% RB, 59.4% WR, 65.7% TE, 44.2% K, 65.6% DEF and 60.8% FLEX. The intervals therefore materially under-cover the nominal target and must not be presented as reliable 80% ranges. These are player-point projection results, not matchup win-probability results.

## Model promotion decision

Do not promote the newer meta-ensemble or position-champion challenger based on this evidence.

- The pooled 2016-2026 scorecard shows the position-specialist challenger has lower MAE than the position-champion and meta-ensemble candidates at every listed position.
- In the 2026 paired whole-week bootstrap, the meta-ensemble was worse than the specialist in MAE for all positions; the DEF difference was especially clear. The meta-ensemble's top-K ranking result improved for FLEX but did not offset its projection error regression.
- The position-champion candidate did not establish a reliable improvement over the specialist in the 16-week 2026 sample. Its pooled MAE was also higher than the specialist across positions.
- Keep the position-specialist model as the experimental point-projection challenger; retain the baseline and all alternatives in the ledger. This is not a production promotion or deployment decision.

## Uncertainty calibration

The original specialist intervals are under-dispersed. The separately scored conformal interval challenger preserves the specialist point forecast and learns a finite-sample 80% split-conformal radius only from earlier finalized errors. Across 2016-2026 it achieved 76.7%-81.8% coverage by position, with the widest intervals for QB and DEF. This is a material calibration improvement, not a guarantee of exact coverage under future distribution shift. Keep reporting coverage and width together, and continue prospective validation on untouched future weeks.

## Remaining evidence limits

The completed replay does not establish maximum prediction accuracy or end-to-end product readiness:

1. Historical weekly roster snapshots are eligibility proxies, not exact point-in-time waiver/player-pool captures.
2. Kickoff+6h is an estimated finality rule, not verified source publication time.
3. Timestamp-complete historical injury, weather forecast, betting-market, depth-chart, transaction and opponent-roster snapshots are not reconstructed.
4. The contextual historical evidence audit is provenance/coverage work; it is not proof those fields are integrated into the point-projection models.
5. The replay evaluates player projections and rankings, not league-specific win probability, lineup regret, waiver success, trade value or championships.
6. 2026 is partial, with 16 completed regular-season weeks in this snapshot. NFL regular-season player outcomes for fantasy playoff weeks are included where present; historical fantasy playoff brackets, conditional advancement, league matchup win/loss and championship decisions are not reconstructed.
7. The separate legal lineup optimizer maximizes projected points and explicitly does not optimize matchup win probability.
8. Real Yahoo authorization, live provider data governance, live recommendation end-to-end testing and prospective pre-kickoff validation remain separate requirements.

## Required promotion standard

A challenger may replace the specialist only after it improves the relevant held-out decision metric on common player cohorts and common cutoffs, demonstrates no material regression in complementary ranking/calibration metrics, passes feature ablation and leakage tests, and is confirmed on untouched future weeks. For lineup decisions, evaluate roster-constrained expected win probability and decision regret against baselines, not player MAE alone. Maintain champion/challenger rollback and immutable prediction snapshots.

## Workflow references

- 2016-2026 chronological replay with specialist conformal intervals: https://github.com/ejbm2001/Fantasy-System/actions/runs/52975769614
- Five-season replay: https://github.com/ejbm2001/Fantasy-System/actions/runs/52971309194
- 2026 blind replay: https://github.com/ejbm2001/Fantasy-System/actions/runs/52971309125
- Full quality checks: https://github.com/ejbm2001/Fantasy-System/actions/runs/52971318225
