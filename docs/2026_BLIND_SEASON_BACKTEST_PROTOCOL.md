# D.N.A. 2026 Blind Season Backtest Protocol

Status: protocol committed for implementation and execution; no accuracy result is claimed by this document.

## Objective

Replay the 2026 NFL fantasy season as if each week were still in the future. Void all 2026 season-to-date player statistics before Week 1. At each later weekly cutoff, expose only information that was available by that cutoff. Generate and lock recommendations before revealing that week's actual results. Score the locked recommendations against actual outcomes and use only already-adjudicated earlier weeks to update model parameters for later weeks.

## Non-negotiable anti-leakage rules

1. Week 1 begins with zero 2026 player production, usage, fantasy points, rankings, or learned 2026 form.
2. For Week N, the feature store may contain 2026 game outcomes only through Week N-1. No current-week or future-week stats, final standings, end-of-season totals, retrospective injury labels, or postgame reports may enter features.
3. Every feature and source record must carry observed_at, received_at, effective_at where applicable, source identity, and a point-in-time eligibility decision. Reject future-dated or late-arriving information for that week's prediction.
4. Freeze and hash each week's input snapshot, model version, scoring rules, eligible player pool, and output before joining actual outcomes.
5. Do not reconstruct unavailable historical injury/news/odds/depth-chart snapshots from current articles or hindsight. Mark them unavailable and exclude affected modules from the historical claim.
6. Never overwrite a locked forecast after results arrive. Corrections are append-only adjudication events.
7. Any learning update for Week N may use only outcomes from Weeks 1 through N-1. Preserve a frozen no-learning control model and a simple baseline.
8. Separate model development weeks from evaluation weeks. Report the chronological holdout independently; do not tune on the holdout and then report it as untouched.

## Coverage

Score QB, RB, WR, TE, K, DEF/ST independently, plus FLEX and full lineup construction. Include weekly player projections/rankings, start/sit comparisons, waiver/add/drop value where historical availability can be verified, injury/role-change beneficiaries where timestamped evidence exists, and matchup win probability only where complete league rosters, scoring, opponent lineups and settings are available.

## Required point-in-time inputs

- NFL schedule, kickoff times, player/team identity and position eligibility.
- Weekly player statistics and usage (passing/rushing/receiving, targets, carries, routes/snaps when available, touchdowns, turnovers, kicking and defensive outcomes).
- Historical availability/roster status and player pool as of each decision cutoff.
- League scoring and roster settings for custom scoring; otherwise publish separate standard, half-PPR and full-PPR evaluations.
- Pre-kickoff context (opponent, venue, rest, weather, market totals/lines, injury/depth chart/news) only when a timestamped historical snapshot is available.
- Data provenance, retrieval timestamps, corrections and source finality.

A missing source is an explicit coverage gap, not permission to infer or backfill with current knowledge.

## Metrics

For every position and week, report sample size and coverage alongside:
- Projection error: MAE, RMSE, signed bias, median absolute error.
- Ranking quality: Spearman rank correlation, top-12/top-24 hit rate where position-appropriate, and top-k regret.
- Decision quality: start/sit winner rate and points gained/lost versus the best eligible alternative; waiver pickup value versus the best actually available alternative.
- Probability quality: Brier score, log loss, reliability bins and calibration error, only for forecasts with explicit probabilities.
- Roster quality: optimal-lineup regret and lineup points versus baseline, only when the exact eligible pool and roster rules are known.
- Risk quality: boom/bust classification and interval coverage, reported separately from point accuracy.

Compare D.N.A. against (a) position-specific recent-history/season-to-date baseline using only prior weeks, (b) a consensus projection baseline if timestamped pregame projections are available, and (c) a frozen D.N.A. model with no in-season learning. Never compare to a baseline reconstructed from final season totals.

## Learning and safeguards

Use earlier-week adjudicated outcomes to update position-specific calibration, usage priors, uncertainty intervals and module weights. Use shrinkage and minimum sample thresholds; do not let one high-variance week dominate. Maintain champion/challenger versions, record every parameter change and reason, and evaluate each change on subsequent weeks. Keep scoring rules, player identity, team/position changes and data corrections versioned. Do not train on the same week being evaluated.

## Required outputs

1. Immutable pregame recommendation ledger, one record per player/week/position and one record per decision.
2. Actual-results adjudication ledger with source, finality, correction history and scoring-rule version.
3. Weekly and cumulative position scorecards; separate early-season, mid-season and chronological holdout results.
4. Error taxonomy: projection miss, role/usage miss, availability miss, identity/data error, scoring error, ranking error, calibration error, missing-evidence gate.
5. Champion/challenger learning report with before/after performance on later unseen weeks.
6. Reproducible run manifest: code commit, data snapshot hashes, cutoff timestamps, model version, configuration and test results.

## Execution gate and current limitation

The 2026 season is not complete at the time this protocol is prepared. Only completed games/weeks may be adjudicated; future or in-progress games must remain unscored. A full-season report must wait until all scheduled games and statistical corrections are final.

Before claiming a blind historical backtest, verify that point-in-time source snapshots exist for every feature used. The repository's current integration notes identify projection-generation and waiver-ranking limitations and state that start/sit probabilities are uncalibrated. Therefore, a passing API/CI suite or a synthetic replay is not proof of recommendation accuracy. If no archived pregame recommendation ledger exists, this is a point-in-time historical simulation, not a true replay of recommendations actually issued in 2026. Label the distinction clearly.

## Acceptance criteria

- Zero current-week/future-week statistical leakage in automated tests.
- Week 1 feature set contains no 2026 player performance.
- Week N feature set contains no 2026 results after Week N-1.
- Locked predictions remain unchanged after adjudication.
- All positions have separate scorecards and explicit coverage counts.
- No metric is reported without sample size, baseline and data-coverage disclosure.
- Learning changes are trained on prior weeks and validated on later unseen weeks.
- Missing historical context is reported as unavailable, never silently imputed.
- No production deployment, Yahoo roster write, or merge to main is part of this backtest task.
