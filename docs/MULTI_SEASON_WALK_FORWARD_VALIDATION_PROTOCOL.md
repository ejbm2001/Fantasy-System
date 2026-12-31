# D.N.A. Multi-Season Walk-Forward Validation Protocol

## Purpose

Extend the 2026 blind replay into a five-season evaluation without claiming that historical feeds contain point-in-time information they do not actually preserve. The goal is to test year-to-year stability, position-specific accuracy, ranking quality, uncertainty calibration, and decision value under identical league scoring.

## Non-negotiable data rules

1. Use only seasons with complete, reproducibly sourced outcomes; record the exact season range and exclusions in the run manifest.
2. For each weekly forecast cutoff, use only records whose source-observed or publication timestamp proves they were available by that cutoff. Retrieval time is not a substitute for observation time.
3. Historical roster/waiver eligibility requires a timestamped snapshot or an explicitly labeled proxy. Never describe a reconstructed candidate pool as the exact historical pool.
4. Exclude untimestamped injury, inactive, weather, market, depth-chart, transaction, and usage features from point-in-time inference. They may be used only in separately labeled descriptive analyses.
5. Preserve source URLs, release identifiers, payload hashes, schema versions, row counts, coverage, and known limitations for every season.
6. Never tune a model on a season and report that same season as untouched validation.

## Evaluation design

- **Outer evaluation:** chronological season holdouts. Train/initialize using only data preceding each evaluated season; score each evaluated season independently and report every season, not just a pooled average.
- **Inner evaluation:** within-season weekly walk-forward replay. At each weekly cutoff, update only from earlier outcomes that satisfy the result-finality policy.
- **Cold-start evaluation:** separately report Week 1 and early-season performance so a model is not rewarded for information unavailable at the start of a season.
- **Position cohorts:** QB, RB, WR, TE, K, DEF/ST, and legal roster-constrained FLEX. Keep player-point estimation, player ranking, lineup selection, and matchup win probability as separate tasks.
- **Scoring:** use a versioned scoring compiler. Run the Return of the Masters scoring profile as the primary profile and retain standard scoring cohorts only as separately labeled comparisons.
- **Baselines:** preseason prior, season-to-date rolling baseline, calibrated position specialist, adaptive ranking challenger, and any newly proposed model. All models must use the same eligible player pool and forecast cutoff.
- **Ablations:** remove one feature family at a time only when that family has valid point-in-time coverage; report coverage loss as well as metric change.

## Required metrics

### Projection quality
MAE, RMSE, signed bias, median absolute error, and error by week, season, position, role, and usage tier.

### Ranking quality
Spearman rank correlation, top-5/top-12 hit rate, NDCG where appropriate, and pairwise ordering accuracy. Report candidate-pool size and tie handling.

### Uncertainty quality
P10/P50/P90 interval coverage and width, quantile loss, and calibration by position and season. Do not infer confidence from a point estimate alone.

### Decision quality
For legal lineup decisions, compare the chosen lineup against the best hindsight-legal lineup only as a regret diagnostic, never as a pregame feature. Report expected points, realized points, replacement-level opportunity cost, and decision regret. For matchup win probability, report Brier score, log loss, calibration curves, and performance against a simple league-scoring baseline. Do not claim matchup win-probability validation until opponent lineups, scoring settings, and full lineup constraints are available at the same cutoff.

### Statistical uncertainty
Use paired resampling by complete weekly slate and season, not independent player rows. Report confidence intervals, effective number of weeks/seasons, and per-season direction of effect. Five seasons still represent a limited number of independent NFL seasons.

## Promotion gates

A candidate may become a challenger only after:
- reproducible manifests and immutable pregame ledgers are generated;
- all evaluated models share identical eligible cohorts and scoring;
- no future data or post-cutoff identity/availability information enters features;
- results are reported per season and pooled with uncertainty intervals;
- no material regression occurs in a critical position or decision metric;
- improvements persist across more than one untouched season or holdout block;
- the candidate passes source-governance, tenant-isolation, and decision-safety tests.

A candidate may become the production point champion only after a prospective shadow period and review of all failures. A model that improves MAE but harms top-K ranking, interval calibration, or lineup decision value must not be promoted automatically.

## Current baseline and known blockers

The current 2026 replay covers 16 completed regular-season weeks and 13,295 player/team-defense results. It is a single-season chronological simulation, not a five-season test and not a replay of archived original D.N.A. forecasts. Its weekly roster snapshots are not exact timestamped availability records; result finality uses an estimated kickoff-plus-six-hours rule; and historical injury, weather, betting-market, full depth-chart, waiver, and opponent-roster snapshots are incomplete or unavailable.

The current calibrated position-specialist model remains the point-estimation benchmark. Adaptive ranking remains a separate challenger where its top-12 results are stronger. The weighted meta-ensemble and walk-forward champion selector have not demonstrated a point-MAE improvement over the specialist and must not be promoted.

Before describing a five-season result as point-in-time validated, acquire and validate season-by-season historical source coverage and timestamp semantics. If a season lacks defensible cutoff-time evidence, include it only in a clearly labeled retrospective baseline analysis, not in the leakage-safe primary scorecard.

## Required report artifacts

- Per-season source and eligibility manifest with hashes.
- Per-season and pooled position scorecards.
- Weekly walk-forward prediction and outcome ledgers.
- Model comparison with paired week/season bootstrap intervals.
- Feature-family coverage and ablation report.
- Calibration and interval-coverage report.
- Explicit exclusions, missingness, and unresolved data-rights issues.
- Machine-readable summary identifying which results are point-in-time valid, proxy-based, or retrospective only.
