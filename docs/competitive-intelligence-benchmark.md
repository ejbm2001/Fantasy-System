# D.N.A. Competitive Intelligence Benchmark

**Status:** Permanent product requirement; implementation and evaluation are staged.  
**Tracking:** GitHub issue #7.  
**Owner:** D.N.A. engineering/product roadmap.

## Purpose

Continuously compare D.N.A. with leading fantasy-football platforms and decision tools. The goal is not to imitate feature lists; it is to identify measurable gaps and determine whether D.N.A. improves the quality of league-specific decisions.

## Benchmark set

Maintain a dated, source-linked review of:

- FantasyPros
- RotoWire
- Yahoo Fantasy
- ESPN Fantasy
- Sleeper
- 4for4
- PlayerProfiler

The list may evolve, but additions and removals require a documented rationale.

## Capability scorecard

Every row must carry one of these evidence labels:

- **Advertised:** Publicly described by the competitor; not independently tested.
- **Implemented:** Present in D.N.A. source code.
- **CI-verified:** Automated tests pass for the exact recorded commit.
- **Live-verified:** Successfully exercised against an authorized live provider or production-like service.
- **Outcome-validated:** Measured against independently sourced real-world outcomes with a disclosed sample.

| Dimension | What to compare | D.N.A. evidence required |
|---|---|---|
| League connectivity | Yahoo, ESPN, Sleeper and other provider support | Authenticated imports, tenant isolation, refresh and failure recovery |
| League truth | Scoring, roster slots, waivers, playoffs, eligibility | Source-attributed Truth Profile and fail-closed Truth Lock |
| Projections | Point estimates, ranges, updates and positional coverage | Versioned pre-decision projections and source timestamps |
| Rankings | Overall and positional ranks, custom scoring | Pre-kickoff ranking snapshots and cohort-based accuracy |
| Availability | Injuries, practice, inactives, depth charts, transactions | Fresh, corroborated, entity-linked evidence and conflict handling |
| Game environment | Weather, roof, wind, totals, spreads and matchup | Kickoff-aligned evidence with freshness and uncertainty |
| Start/sit | Player comparisons and lineup optimization | Matched counterfactual outcomes and regret/decision-value reporting |
| Waivers | Available pool, add/drop, FAAB and priority | Complete-pool verification, acquisition outcomes and horizon value |
| Trades | Fair value, roster fit and schedule context | League-specific counterfactual value and post-trade outcomes |
| Opponent intelligence | Rosters, transactions, needs and likely targets | League-scoped evidence, uncertainty and monitoring/blocking cost analysis |
| Matchup planning | Current matchup, future schedule and playoffs | Scenario-based win probability with calibration and uncertainty |
| Accuracy transparency | Historical performance and corrections | Immutable prediction ledger, sample sizes and public correction history |
| Product quality | Mobile UX, accessibility, privacy, security, pricing | Reproducible product checks and documented security review |

## Matched evaluation protocol

Competitor comparisons must use the same:

1. League scoring and roster rules.
2. Player pool and player-availability cutoff.
3. Data retrieval cutoff and decision deadline.
4. Position, scoring format, season/week and evaluation cohort.
5. Final-stat source and scoring rules.

Preserve the exact recommendation/projection, source, timestamp, model/version, league configuration hash and evidence snapshot before kickoff or transaction deadline. Never reconstruct a forecast after the outcome is known.

## Outcome metrics

Report, as applicable:

- Projection MAE and RMSE.
- Ranking Spearman correlation and top-K hit rate.
- Start/sit actual point differential and decision regret avoided.
- Waiver acquisition success, replacement value and short-/long-horizon value.
- Matchup win-probability Brier score, log loss and calibration curves.
- Performance by position, scoring format, week, injury/role-change condition and forecast horizon.
- Sample size, uncertainty intervals, missing-data rate and exclusions.

Do not claim superiority from synthetic fixtures, isolated weeks, raw win rate without cohort controls, or uncalibrated probabilities. A claim requires a pre-registered evaluation plan, adequate sample size and reproducible evidence.

## Competitive research controls

For every competitor claim, record the public source URL, retrieval timestamp, product tier/plan, region if relevant, and access limitations. Distinguish public marketing claims from observed behavior. Do not bypass access controls, violate terms, or treat competitor projections as authoritative truth. Competitor data is a benchmark, not recommendation evidence.

## Operating cadence

- **Weekly in season:** Review material product/data changes and D.N.A. benchmark health.
- **Monthly:** Refresh capability gaps, pricing/plan notes and roadmap priorities.
- **Preseason and postseason:** Run a full matched benchmark review.
- **Each model release:** Run champion/challenger evaluation, record rollback criteria and preserve results.

## Release gates

Before any public superiority claim:

- The capability matrix is dated and source-linked.
- D.N.A. implementation status is backed by exact commits and test runs.
- Live integrations are explicitly distinguished from fixture-only tests.
- The matched evaluation is reproducible and uses independent outcomes.
- Sample sizes, confidence intervals, calibration and exclusions are disclosed.
- Material regressions and known weaknesses are reported alongside strengths.

This benchmark program does not authorize merging to `main`, production deployment, paid data acquisition, or changes to provider scopes.

## Continuous integration

The repository CI workflow is configured to run on pushes to `dna/**` development branches. The same workflow is also configured for pull requests targeting `feature/**` integration branches. Each benchmark or decision-engine change must retain the exact tested commit and workflow run in its completion ledger.


The initial dated competitor capability snapshot is maintained in [competitive-capability-baseline-2026-12-17.md](competitive-capability-baseline-2026-12-17.md). Treat it as a source-linked vendor capability inventory, not an outcome-accuracy ranking.
