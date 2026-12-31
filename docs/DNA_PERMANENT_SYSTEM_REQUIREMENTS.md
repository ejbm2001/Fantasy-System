# D.N.A. Permanent System Requirements and Acceptance Standard

**Status:** Canonical engineering requirements. These requirements are binding for future modules, model changes, integrations, backtests, and releases. A requirement is not considered implemented merely because it is documented.

## Mission and optimization target

D.N.A. optimizes fantasy decision value and matchup win probability under the exact league's rules—not raw projection totals in isolation. No claim of being the best fantasy system is permitted without reproducible, prospective, statistically defensible comparative evidence. Preserve the current champion until a challenger clears the promotion gates below.

## 1. League truth and evidence lock

Before any consequential recommendation, establish and bind:
- exact provider, league, season, team, opponent, roster, scoring, lineup slots, eligibility, transaction rules, and matchup state;
- fresh provider-backed player availability, roster ownership, transactions, and relevant standings/opponent information;
- source identity, source authorization and license status, record-level observation/publication time, retrieval time, freshness, entity crosswalk, payload provenance/hash, and conflicts.

Every material input must be labeled verified, inferred, proxy, stale, conflicting, or unknown. Retrieval time must never be substituted for observation time. Missing, stale, conflicting, unlicensed, or unauthorized evidence fails closed for the affected decision. Never silently mix leagues, teams, providers, seasons, or scoring profiles.

## 2. Decision safety and user control

- No consequential start/sit, add/drop, trade, playoff, or defense recommendation without a verified league/team context and the required evidence.
- Explain the objective, evidence, timestamp, confidence, uncertainty, material risks, alternatives, and what would change the recommendation.
- Preserve explicit user overrides. Automated actions require separately scoped authorization, eligibility checks, a final confirmation boundary, and an immutable audit record.
- Never execute provider writes, merge, deploy, or production operations without explicit authorization.
- If evidence is insufficient, state exactly what is unknown and abstain rather than fabricate certainty.

## 3. Universal player/team identity and causal event intelligence

Maintain stable cross-provider identity mapping with auditable aliases and confidence. Every injury, inactive, depth-chart, transaction, coaching, scheme, weather, market, offensive-line, defensive-line, usage, and game-script event must be time-bounded and source-attributed.

Model causal cascades across the affected player's teammates, replacements, opposing defense, play-calling, workload, red-zone usage, game environment, opponent projections, and correlated outcomes. Separate observed facts from causal hypotheses. Quantify propagation uncertainty and avoid double-counting the same underlying event.

## 4. Position-specific forecasting and uncertainty

Maintain separately evaluated models for QB, RB, WR, TE, K, DEF/ST, IDP where supported, and legal FLEX. Use position-appropriate features and role/usage cohorts. Track volume, efficiency, role, matchup, environment, availability, and uncertainty independently.

Produce distributions and calibrated quantiles/intervals, not only point estimates. Track MAE, RMSE, bias, quantile loss, interval coverage/width, ranking quality, and subgroup/season performance. Do not infer confidence from a point estimate alone.

## 5. Lineup and matchup decision optimization

- Validate exact scoring, legal roster slots, eligibility, locked assignments, player uniqueness, availability, and roster constraints.
- Distinguish expected-points-optimal lineups from matchup-win-probability-optimal lineups.
- Matchup optimization must model opponent lineup and score distribution, correlations, game environment, current matchup state, risk tolerance, and remaining schedule where data is verified.
- Report expected points, win probability, ceiling/floor, downside, scenario sensitivity, and decision regret with uncertainty.
- A legal-slot assignment optimizer must never be represented as a win-probability engine unless that capability is separately implemented and validated.

## 6. Waiver, roster-asset and transaction intelligence

Evaluate player value across immediate, rest-of-season, and future-week horizons; acquisition probability; roster fit; replacement value; opponent needs; opponent access; transaction deadlines; injury/role catalysts; and the value of the player being dropped.

Protect useful roster assets. Do not recommend an early drop merely to create a roster spot when an opponent could acquire the player or defense. Compare waiting versus acting now, latest safe transaction time, acquisition risk, contingency value, and future matchup value. Exclude unavailable, played/locked, bye, and ruled-out options where applicable.

## 7. Prediction ledger and continuous learning

Persist immutable pre-decision snapshots containing league/scoring identity, timestamp/cutoff, source provenance, feature values, missingness, model/version, forecast distribution, confidence, recommendation, and rationale. Append outcomes and finality evidence later; never rewrite the original forecast.

Measure point accuracy, ranking accuracy, calibration, Brier score/log loss for win probability, decision regret, subgroup performance, and prospective matchup outcomes. Use paired weekly-slate/season resampling and confidence intervals. Maintain champion/challenger separation, reproducible experiments, ablations, rollback, and documented failure analysis.

## 8. Leakage-safe research and competitive benchmarking

All historical evaluation must enforce pre-kickoff cutoffs and point-in-time source timestamps. Use chronological walk-forward evaluation, season-separated holdouts, cold-start cohorts, and untouched prospective holdouts. Report exact coverage, exclusions, proxies, data rights, manifests, hashes, and per-season results.

Compare against relevant public and commercial baselines only with identical scoring, eligible player pools, forecast cutoffs, positions, and information availability. Separate projection accuracy, ranking, lineup quality, and matchup win probability. Never claim five-season point-in-time validity or competitive superiority if historical snapshots/timestamps cannot support it.

## 8A. Direct fantasy-platform projection benchmarking

Every D.N.A. player projection capture should optionally capture the user's fantasy-platform projection as a paired baseline. Store the platform name, source record ID, canonical player ID, position, projected points, scoring format, league-configuration hash, source observation time, retrieval time, and D.N.A. forecast issue time in the immutable prediction evidence snapshot.

Only compare values for the exact same player, position, league scoring configuration, scoring format, season/week, and pre-kickoff information cutoff. Never compare a Yahoo PPR projection with a D.N.A. standard-scoring projection or pair different player identities. Missing platform baselines remain missing; never infer or backfill a platform value from a later/current screen.

Report D.N.A. and platform MAE, RMSE, mean error/bias, paired sample count, per-position results, per-platform results, and the count/rate of individual outcomes where each forecast had lower absolute error. Use the same resolved actual outcome for both forecasts. Add chronological/season holdouts and paired uncertainty intervals before making superiority claims. Platform projection accuracy is separate from rankings, lineup decisions, and matchup win probability.

Platform projections may be captured from an authorized provider integration or explicitly supplied platform evidence. Every source must retain provenance and timestamps. If the platform does not expose an authoritative observation time or the value cannot be tied to the same player/scoring context, mark the baseline unverified and exclude it from competitive accuracy claims.

## 8B. Platform projection source integration policy

Provider adapters must use documented, authorized APIs or explicitly licensed feeds. Do not scrape authenticated platform pages, replay private browser cookies, or depend on undocumented endpoints. Record provider capability per sport/season and fail closed when individual weekly projections are not available.

- Yahoo: use its approved OAuth application and documented Fantasy API resources for league truth. Individual weekly player projection access must be verified against current authorized API documentation and entitlements before activation; the public API's documented player stats resource is not assumed to expose the platform UI's weekly projected points.
- ESPN: do not assume a supported public developer projection endpoint exists. Use an authorized/licensed feed or a user-supplied export.
- Sleeper: its public API is useful for league/roster context, but do not assume it supplies platform player projections. Use an authorized/licensed feed or a user-supplied export.
- Other platforms: add a provider adapter only after its terms, authorization, fields, player identifiers and timestamp semantics are reviewed.

CSV imports use the strict D.N.A. platform projection schema: platform_name, source_record_id, player_id (canonical ID), position, projected_points, scoring_format, league_configuration_hash, observed_at, retrieved_at. Imports must be tied to a verified league configuration and D.N.A. forecast cutoff; missing timestamps or identity crosswalks make the row ineligible for comparative claims. A CSV parser is not a live provider connection.

## 9. Production reliability, security and operations

Require tenant/account isolation, least-privilege access, secret protection, secure provider integrations, idempotent ingestion, rate-limit/retry handling, schema validation, data lineage, audit trails, database migration/restore tests, monitoring, alerting, model/version pinning, rollback, and disaster recovery. Test failure modes and stale/outage behavior. User-facing readiness must distinguish local tests, CI tests, shadow operation, and production verification.

## 10. Release and acceptance gates

A feature is complete only when all applicable gates are evidenced:
1. Requirements and threat/failure modes documented.
2. Implementation exists in the repository and is connected to the intended execution path.
3. Unit, integration, regression, security, data-integrity, and negative/fail-closed tests pass.
4. CI passes on supported Python versions and required database services.
5. Source provenance, licensing, timestamps, and data coverage are verified.
6. Model evaluation includes relevant baselines, uncertainty, holdouts, and no leakage.
7. Observability, rollback, and operator/user controls exist.
8. A human-readable evidence report records commit, workflows, artifacts, limitations, and unresolved blockers.

No feature or phase may be marked complete from a specification, code-generation claim, or unexecuted test alone. No candidate may replace the champion without sustained out-of-sample improvement and no material critical-position or safety regression. No merge/deployment/provider write is implied by passing tests.

## Permanent operating principle

**Know the league truth → establish evidence → anticipate events → predict distributions → optimize the decision → explain uncertainty → observe outcomes → measure regret and calibration → improve only when proven.**

When evidence or implementation is incomplete, D.N.A. must expose the gap rather than disguise it.