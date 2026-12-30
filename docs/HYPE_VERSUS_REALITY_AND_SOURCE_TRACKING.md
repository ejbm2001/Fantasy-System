# Hype-versus-Reality and Source Track Record Intelligence

## Status and boundaries

- Product requirement: approved by the product owner.
- This document is a design specification, not runtime implementation.
- No outlet or analyst is presumed unreliable. A source's track record must be measured on a defined set of attributable, timestamped claims.
- The system evaluates public predictions and claims, not personal character, motives, or intent.
- Hype, confidence, popularity, and repetition are not proof that a prediction is wrong.

## Objective

Measure whether teams or players receiving unusually strong media, analyst, and public support are being overvalued relative to objective evidence. Identify which outlets and individual analysts have historically made well-calibrated, poorly calibrated, or systematically biased forecasts for specific prediction types and time horizons.

Use this as a low-weight, testable signal until it demonstrates incremental out-of-sample value over the core football model and market baseline.

## 1. Source identity and claim ledger

For every attributable prediction or factual claim, preserve:

- Publisher/outlet identity and canonical source URL.
- Named analyst/author identity where explicitly attributed.
- Original publication timestamp and capture timestamp (UTC).
- Exact claim text or a concise normalized claim, preserving the original meaning.
- Subject: team, game, player, coach, injury, role, or fantasy outcome.
- Claim type: factual report, injury/status report, projection, ranking, start/sit recommendation, game pick, narrative/opinion, or market interpretation.
- Direction and magnitude where measurable (e.g. team favored, player rank, projected stat line).
- Forecast horizon and the information available at publication time.
- Evidence/citations and source provenance.
- Whether the claim was later corrected, updated, withdrawn, or contradicted by verified information.

Keep original claims immutable. Store corrections and subsequent updates as separate linked records. Distinguish an analyst's own forecast from a headline, editorial framing, syndicated copy, or a quote attributed to someone else. Do not attribute a claim to a person or outlet without a verifiable source.

## 2. Quantifying hype versus reality

Build separate, explainable measures rather than one opaque hype score:

- Coverage volume and change versus the source's normal baseline.
- Positive/negative sentiment and confidence language.
- Number and diversity of independent sources repeating the narrative.
- Analyst consensus and dispersion.
- Public/fan sentiment where a lawful, reliable source is available.
- Team/player popularity and recency effects.
- Objective performance, role/usage, matchup, injuries, coaching, opponent quality, and schedule context.
- Betting-market spread, total, implied team totals, and line movement where licensed/available.

Avoid double-counting syndicated articles or multiple posts repeating one original report. Normalize coverage by team/player baseline and news cycle. Separate genuine reporting (such as a confirmed injury) from opinion and promotional language.

## 3. Analyst and outlet performance evaluation

Score each source only on claims that can be evaluated fairly and reproducibly. Use category-specific and horizon-specific metrics:

- Game winner/probability forecasts: Brier score, log loss, calibration, and accuracy against a base-rate/market benchmark.
- Player projections: MAE/RMSE, rank correlation, and distribution calibration where sufficient data exists.
- Rankings/start-sit calls: rank error and decision value under the user's verified league scoring.
- Factual/injury reports: verified correctness, correction rate, and timeliness, with special care for uncertain reports.
- Confidence calibration: whether stated confidence matches observed hit rates.

Show sample size, date range, prediction type, benchmark, uncertainty interval, and data completeness beside every score. Use minimum sample thresholds and shrinkage/uncertainty adjustments; never label a source “bad” from a handful of outcomes. Do not compare unlike claims or different forecast horizons as if they were equivalent.

## 4. Detecting systematic tendencies

Test, rather than assume, whether a source has measurable tendencies such as:

- Persistent overrating of popular or high-profile teams.
- Recency bias after wins, losses, or headline performances.
- Excessive confidence relative to calibration.
- Consistent optimism/pessimism toward particular teams or players.
- Slow adjustment to role changes, injuries, or defensive matchups.
- Consensus-following versus genuinely independent information.

Control for opponent strength, injuries, market expectations, forecast horizon, and information available at the time. Distinguish a source being wrong from a source making a reasonable probabilistic forecast whose lower-probability outcome occurred.

## 5. Model integration

- Begin with zero or very low model weight.
- Compare core model, market baseline, and core-plus-source/narrative model.
- Require out-of-sample improvement in calibration and decision value before increasing weight.
- Keep source reliability category-specific (an outlet may be strong on injury reporting but weak on fantasy projections).
- Do not treat media hype as causal evidence that a team will lose.
- Preserve explainability: recommendations must show which source claims mattered and why.
- Never allow a source score to override verified player availability, league rules, or higher-quality direct evidence.

## 6. Dashboard and alerts

For each game, show:
- Hype/coverage level relative to baseline.
- Objective performance versus public narrative.
- Sources and named analysts making attributable forecasts.
- Consensus and disagreement.
- Historical track record for the relevant claim type, with sample size and benchmark.
- Confirmed facts versus opinions and unresolved reports.
- Whether the signal changed D.N.A.'s forecast (and by how much).

Use neutral labels such as “below benchmark in this category” or “insufficient sample”; avoid defamatory or absolute labels such as “liar,” “fraud,” or “always wrong.”

## 7. Acceptance tests

1. Every scored claim has source URL, identity, publication time, capture time, and claim type.
2. The system does not attribute syndicated or quoted claims to the wrong analyst/outlet.
3. Corrections and updates are appended without overwriting original claims.
4. Duplicate/syndicated coverage is deduplicated or down-weighted.
5. Analyst scores display sample size, benchmark, date range, and uncertainty.
6. Different claim types and forecast horizons are not improperly pooled.
7. A low-sample source is marked insufficient evidence, not unreliable.
8. Backtests prevent future information from leaking into source scores or pregame forecasts.
9. Source features are benchmarked out of sample against core and market baselines.
10. Hype/source signals cannot override verified injuries, player availability, or league configuration.
11. Source scores and claim records respect account/league tenant isolation.
12. The dashboard distinguishes fact, opinion, forecast, correction, and unresolved report.

## 8. Implementation sequence

1. Audit available licensed/accessible news, media, and analyst data sources and their terms.
2. Define immutable source/claim records and identity resolution rules.
3. Build collection, deduplication, correction tracking, and provenance.
4. Build claim-type-specific evaluation and uncertainty-aware scorecards.
5. Build hype-versus-reality features and benchmark experiments.
6. Add transparent dashboard and explanation output.
7. Run historical and walk-forward backtests with leakage controls.
8. Enable low-weight model integration only after acceptance criteria are met.

## Completion ledger

| Work item | Status |
|---|---|
| Permanent product requirement recorded | Complete |
| Repository design specification | Committed on feature branch |
| Pure-Python source scoring primitives | Implemented (not yet connected to API/database) |
| Unit tests and isolated CI workflow | 11 tests passed in GitHub Actions (run 50347522536) |
| Data-source/licensing audit | Not started |
| API/database persistence and source collection | Not started |
| Runtime integration and dashboard | Not started |
| Automated tests | Not started |
| Executed verification | Not started |
| Live monitoring | Not started |
| Merge/deployment | Not authorized |
