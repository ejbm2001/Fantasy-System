# D.N.A. 2026 Blind Backtest — Execution Runbook

## What is implemented

- `dna/blind_backtest.py`: point-in-time feature eligibility, immutable pregame forecast locks, final-result scoring, position scorecards, conservative bias update, and prior-week history restricted by both week and result-finalization timestamp.
- `scripts/run_blind_backtest.py`: chronological JSON replay for a transparent baseline.
- `tests/test_blind_backtest.py`: tests for Week 1 zero-current-season performance, Week N cutoffs, late-arriving information, pre-kickoff locks, immutable forecasts, final-only adjudication, six-position coverage, and learning cutoffs.

## Critical distinction

This first executable replay is a **transparent baseline**, not yet the integrated D.N.A. recommendation engine. It produces a defensible reference ranking using a preseason prior and only finalized earlier-week results. It does not prove that the full D.N.A. intelligence stack was accurate. The production decision engine still needs an adapter that turns its point-in-time evidence and scenario outputs into the same `PregameProjection` ledger.

No archived pregame recommendation snapshots should be invented. If the 2026 season does not have an archived point-in-time D.N.A. ledger, results must be labelled a retrospective simulation. Injury/news, weather, betting-market, depth-chart, availability and waiver-pool modules are scored only if their original timestamped snapshots and historical player-pool eligibility are supplied.

## Input contract

The runner consumes one UTF-8 JSON file:

```json
{
  "season": 2026,
  "scoring_format": "PPR",
  "weeks": [
    {
      "week": 1,
      "issued_at": "2026-09-10T12:00:00Z",
      "players": [
        {
          "player_id": "GSIS_PLAYER_ID",
          "name": "Player Name",
          "position": "RB",
          "preseason_prior": 12.4,
          "kickoff_at": "2026-09-10T20:00:00Z",
          "source_snapshot": "sha256-or-source-id"
        }
      ]
    }
  ],
  "actual_results": [
    {
      "player_id": "GSIS_PLAYER_ID",
      "position": "RB",
      "week": 1,
      "actual_points": 14.8,
      "finalized_at": "2026-09-12T10:00:00Z",
      "source": "nflverse:stats_player_week",
      "final": true
    }
  ]
}
```

The example is schema-only, not real player data. Use the same scoring format for the preseason prior and actual points. Include the exact eligible player pool for each week; do not use a current roster to reconstruct a past waiver pool. A player without a verifiable pregame kickoff and eligibility snapshot must be omitted from decision-level claims and counted as a coverage gap.

## Run

After installing the project and dev dependencies:

```bash
python scripts/run_blind_backtest.py --input data/backtest/2026-input.json --output artifacts/2026-baseline-report.json
```

The output contains the immutable forecast ledger, weekly scorecards, and cumulative scorecards for QB, RB, WR, TE, K, and DEF. FLEX and matchup win-probability testing require exact league scoring, roster rules, and opponent/eligible-player snapshots; they are not inferred from individual player scorecards.

## Scoring and learning policy

- Only final outcomes are scored.
- Only earlier-week outcomes finalized by the next week's `issued_at` may enter rolling history.
- No current-week outcome enters its own forecast.
- A locked forecast is immutable.
- Every position is reported separately with sample size and missing-data coverage.
- Never tune on the chronological holdout and report it as untouched.
- Preserve the frozen baseline when adding a D.N.A. challenger.

## Still required before a full D.N.A. accuracy claim

1. Obtain the archived preseason player pool and preseason priors with provenance.
2. Build weekly eligible-player and kickoff snapshots for the 2026 schedule.
3. Connect the real D.N.A. scenario/projection output to the pregame ledger without hindsight features.
4. Retrieve and reconcile final NFLverse player-week results using the repository's existing results adapter.
5. Add timestamped historical availability, injury, weather, market, depth-chart and waiver snapshots where available.
6. Run the full chronological replay; report each position's sample size, MAE/RMSE/bias, ranking hit rate, regret, baseline comparison, and missing-data coverage.
7. Train only on prior adjudicated weeks; reserve later weeks as a chronological holdout.

A green unit-test/CI run validates code contracts, not predictive accuracy. A baseline report is not a D.N.A. performance claim.
