# NFL Storyline, Team Dominance, Hype and Source Intelligence — Full Blueprint

## 1. Mission and operating principles

D.N.A. will maintain a continuously updated, evidence-backed view of all 32 NFL teams from the offseason through the final game. It will use that view to improve team-strength forecasts, player-role forecasts, fantasy draft decisions, weekly lineup decisions, waivers, trades, and opponent-aware roster strategy.

The system must answer five different questions without collapsing them into one score:

1. **What is known?** What happened, who reported it, when was it published, when did D.N.A. capture it, and how certain is it?
2. **What is changing?** Which team, unit, player role, coaching approach, or depth-chart condition is improving or deteriorating?
3. **What is likely next?** What are the forecasted effects on team performance, player opportunity, and fantasy production?
4. **Who is saying it, and how dependable are they for this type of claim?** Evaluate each source and analyst by category, horizon, calibration, timeliness, and sample size.
5. **Does acting on the information improve a decision?** Test the information against strong baselines before it can materially change D.N.A. recommendations.

Non-negotiable rules:
- Facts, attributed reports, projections, opinions, and rumors remain distinct.
- Every material claim has provenance and two timestamps: original publication and D.N.A. capture.
- Original claims are immutable. Corrections and updates are appended and linked.
- No future information may enter a historical forecast, source grade, or backtest.
- Syndicated repetition is not independent confirmation.
- Source reliability is category-specific; no universal reputation score.
- Team dominance, fantasy opportunity, player projection, and draft value are separate outputs.
- A high evidence score is not a probability of winning, making the playoffs, or producing fantasy points.
- Narrative volume is not causal evidence.
- Uncertainty, missing information, contradictory evidence, and sample size are always visible.
- Human override remains available; D.N.A. explains the evidence and consequences rather than pretending certainty.

## 2. Coverage map: all 32 teams, all relevant phases

Maintain a canonical NFL team registry with stable team IDs, current names, abbreviations, conference/division, season, and effective dates for relocations or name changes. Team identity must not depend on a display name alone.

For every team, maintain a living profile across these domains:

### A. Quarterback room
- Starter identity, health, age/experience, contract and availability context.
- Development indicators: accuracy by depth/area, pressure response, decision-making, sack avoidance, turnover-worthy plays, explosive passing, rushing contribution, and consistency.
- Competition and succession: backup quality, rookie development, veteran competition, role changes, and contingency plans.
- Scheme fit, protection fit, receiver fit, and coordinator/play-caller history.
- Practice participation and verified injury status, distinguished from speculation.
- Fantasy translation: passing volume, efficiency, rushing floor, touchdown environment, receiver concentration, and downside if the starter misses time.

### B. Coaching, scheme and organizational intent
- Head coach, offensive/defensive coordinators, position coaches, play-caller, and documented role changes.
- Historical tendencies adjusted for personnel and game state: pace, neutral-situation pass rate, early-down pass rate, motion, personnel groupings, route concepts, run concepts, blitz/coverage tendencies, fourth-down decisions, and red-zone behavior.
- New-system learning curve, continuity, installation time, public statements versus observed behavior.
- Evidence that a coach's stated intention has actually appeared in practice, preseason, or regular-season usage.
- Separate coaching reputation from demonstrated current-season behavior.

### C. Offensive line and protection
- Starter continuity, position changes, additions/departures, injuries, depth, age, and experience.
- Pass-block and run-block performance, pressure/sack exposure, penalties, communication, and matchup-specific weaknesses.
- Distinguish individual grades from unit performance and opponent-adjusted results.
- Translate into QB time-to-throw/pressure risk, rushing efficiency, RB role viability, and explosive-play opportunity.

### D. Skill-position room and opportunity competition
- QB, RB, WR, TE and specialist depth charts, with effective dates and source confidence.
- Targets, routes, route participation, target share, air yards, first-read share, carries, designed rushes, snap share, red-zone work, goal-line work, two-minute role, third-down role, and blocking role.
- Competition for touches and routes; distinguish nominal depth-chart order from actual deployment.
- Rookie integration, veteran decline, role changes, handcuffs, and next-man-up paths.
- Role stability and volatility, not merely season-to-date averages.
- Player-level opportunity ranges, contingent upside, and downside.

### E. Defense and special teams
- Defensive coordinator/scheme, front-seven, pass rush, run defense, coverage, secondary depth, injuries, and personnel changes.
- Pressure generation, pressure allowed by opponent, coverage tendencies, explosive plays allowed, red-zone defense, tackle efficiency, and opponent-adjusted performance.
- Defense's impact on game script, pace, opponent passing/rushing volume, and the team's own offense.
- D/ST fantasy value kept separate from real-world defensive quality; include sacks, turnovers, return opportunities, scoring environment, opponent QB/OL health, and weather.
- Kicker context: health/practice, offense's ability to reach scoring range, stadium/roof, wind/gusts, temperature, precipitation, and game total.

### F. Roster construction and depth
- Draft capital, free-agent signings, trades, releases, practice-squad elevations, waiver claims, contract incentives where verified, and player availability.
- Starter quality, backup quality, positional redundancy, injury replacement quality, and positional bottlenecks.
- Team continuity and the number/importance of new contributors.
- Do not infer a player's role solely from contract size, draft capital, or coach praise.

### G. Health, availability and recovery
- Injury, practice participation, official game status, expected return, setbacks, workload restrictions, and recovery uncertainty.
- Distinguish injury fact, team designation, reporter estimate, and D.N.A. inference.
- Track injury dominoes: one absence may change another player's snaps, touches, protection, route distribution, or defensive matchup.
- Avoid medical diagnosis. Use publicly reported status and football-role implications only.
- Never let a narrative source override a verified official inactive designation.

### H. Schedule, environment and game context
- Opponent-adjusted strength, schedule sequence, travel distance/time zones, rest differential, short weeks, bye timing, surface, stadium, roof, weather, and altitude where relevant.
- Opponent tendencies by personnel and scheme, not only broad positional rankings.
- Early-season schedule projections are provisional; update with actual opponent performance without using future results.
- Include game totals, spreads, implied team totals, and line movement as benchmarks or supplementary signals, not unquestioned truth.

### I. Team continuity and culture indicators
- Returning coaching staff, QB continuity, offensive-line continuity, returning starters, system continuity, front-office decisions, and documented leadership changes.
- Use observable, attributable indicators. Do not turn vague locker-room language into an unsupported numeric trait.
- Treat culture narratives as low-confidence unless supported by repeated independent, attributable evidence.

### J. Market and public expectations
- Team win totals, game spreads, totals, implied team totals, player markets where lawfully available, ADP, ECR, and market movement.
- Store timestamp, provider, market type, and whether the quote is opening/current/closing.
- Compare D.N.A. against market expectations; do not simply copy market consensus.
- Track market movement separately from public sentiment and analyst opinion.

## 3. Evidence and claim ledger

Use one canonical evidence pipeline for team storylines and media/source claims.

Each record should support:
- Stable claim ID and immutable original record ID.
- Team/player/game/coach/unit entity IDs, including multiple linked entities.
- Publisher, canonical URL, named author, original speaker/quoted source if different, and publisher domain.
- Published-at UTC, captured-at UTC, last-checked-at UTC, and effective event date if known.
- Exact source text or a concise faithful normalized claim; retain a permitted source excerpt and link rather than copying entire copyrighted articles.
- Claim category, subcategory, direction, magnitude, time horizon, and forecast target if measurable.
- Evidence class: verified fact, attributed report, projection, opinion, rumor, correction, or unresolved claim.
- Source reliability for the relevant claim class, evidence strength, independence group, and confidence.
- Related claims, corroborating claims, contradictory claims, correction chain, and supersession state.
- D.N.A. interpretation, affected model features, and decision impact.
- License/terms metadata, retrieval method, retention constraints, and deletion/expiration policy where applicable.

### Evidence-state rules
- **Verified fact:** supported by an authoritative primary record or directly verifiable official information.
- **Attributed report:** a reputable named reporter/outlet reports it; it is not silently upgraded to fact.
- **Projection:** a forecast or estimate with an identifiable author/model and horizon.
- **Opinion:** interpretation without a directly testable factual assertion.
- **Rumor:** unconfirmed claim; retained for monitoring but heavily discounted and never used as a standalone decision trigger.
- **Correction:** new record linked to the original; original is preserved with a visible correction state.
- **Disputed/unresolved:** conflicting evidence remains visible until resolved.

### Provenance and duplicate handling
- Resolve the original report where possible; preserve every republication as provenance.
- Cluster syndicated text, quoted reposts, and repeated social posts into one underlying information event.
- Multiple outlets repeating one wire report count as one origin, not multiple independent confirmations.
- Independent confirmation requires distinct reporting or primary evidence, not merely a different URL.
- Keep source identity separate from the person quoted. A headline writer is not automatically the author of a quoted prediction.
- If author identity is unknown, record unknown rather than guessing.
- Never erase a source's correction history.

## 4. Source and analyst intelligence

Build source profiles at three levels: publisher, named analyst/reporter, and specific recurring data product/show where attribution is possible.

A source profile must be segmented by:
- Claim type: breaking news, injury/status, depth-chart reporting, coaching/scheme, team projection, player projection, ranking, start/sit, waiver/trade, game prediction, and narrative opinion.
- Forecast horizon: same day, weekly, rest of season, offseason, and draft/preseason.
- Subject: team, position, player, or league context.
- Season/era and relevant information environment.

### Source scorecard dimensions
1. **Factual reliability:** independently verified reports, correction frequency, and unresolved/false report rate.
2. **Timeliness:** lead time versus official confirmation or meaningful role change.
3. **Forecast quality:** accuracy plus proper probabilistic scoring where probabilities are supplied.
4. **Calibration:** whether stated confidence matches observed frequency.
5. **Projection error:** MAE/RMSE and distribution-aware error for numerical projections; rank correlation and rank error for rankings.
6. **Decision value:** whether acting on the advice improves outcomes under the actual league rules and available alternatives.
7. **Independence:** whether the source adds new information or mainly repeats consensus.
8. **Stability:** whether performance persists across seasons, teams, and changing information conditions.

Never collapse these into one global label. An analyst may be excellent at injury reporting and weak at weekly player rankings. A reporter may be fast but occasionally wrong; timeliness and correctness are separate.

### Statistical safeguards
- Publish sample size, evaluated dates, category, horizon, benchmark, missingness, and uncertainty interval with every score.
- Apply minimum sample sizes and shrink small samples toward a relevant baseline.
- Use confidence intervals or bootstrap intervals; do not rank sources on tiny score differences.
- Evaluate probability forecasts with Brier score and log loss; assess calibration separately from discrimination/resolution.
- Evaluate point projections with MAE/RMSE and distribution calibration; evaluate rankings with rank correlation and rank error.
- Evaluate binary facts only when a fair resolution rule and resolution date were defined in advance.
- Score only claims with a pre-defined target and outcome. Do not retrospectively reinterpret vague opinions as predictions.
- Separate forecast accuracy from decision value. A correct prediction can still be a bad fantasy decision if the cost/ADP/roster context was poor.
- Do not compare unlike prediction types, seasons, scoring systems, or forecast horizons.
- Use paired comparisons on the same games/players/outcomes when comparing a source with a baseline.
- Report both raw results and uncertainty-adjusted/shrunk estimates.

### Detecting tendencies without assuming motive
Test for measurable tendencies:
- Popular-team or star-player overrating.
- Recency bias after a high-profile performance.
- Excess confidence or overuse of certainty language.
- Slow response to injury, role, scheme, or depth-chart changes.
- Consensus-following versus unique information.
- Persistent team/player optimism or pessimism.
- Headline/body mismatch or promotional framing.
- Repeatedly treating coach statements as confirmed role changes.

Control for opponent, market baseline, ADP, injury availability, forecast horizon, sample size, and information available at publication time. Describe measured tendencies neutrally; never label a person a liar, fraud, or intentionally misleading without a separate substantiated basis.

## 5. Hype, sentiment and narrative measurement

Measure narrative intensity as a descriptive feature, not a direct football-strength signal.

Track separately:
- Coverage count and change versus the team's/player's own historical baseline.
- Independent-source count and concentration (many sources vs one story repeated).
- Positive/negative/neutral framing and confidence language.
- Consensus strength and analyst disagreement/dispersion.
- Public/fan sentiment only when lawful, representative, and methodologically defensible.
- Search/social attention where available under provider terms.
- Whether the narrative is supported by verified role, efficiency, health, coaching, or roster evidence.
- Whether the market already reflects the information.

Normalize coverage by news cycle, team/player baseline, season phase, and major events. A major injury or trade naturally creates more coverage; volume alone should not imply overhype.

Outputs:
- **Narrative intensity:** low/typical/elevated relative to baseline.
- **Narrative direction:** positive/negative/mixed.
- **Independence:** broad independent confirmation vs concentrated repetition.
- **Evidence alignment:** supported, mixed, unsupported, or insufficient evidence.
- **Hype gap:** only when objective evidence and narrative measures are independently valid and comparable.
- **Model sensitivity:** exact forecast/decision change caused by this feature, if any.

Never infer that a team will lose because it is popular, heavily covered, or hyped. The hypothesis is that narrative can distort human valuations; it must be tested against ADP, market expectations, and actual decision outcomes.

## 6. Team dominance engine: real football strength

Build a team-level strength estimate from independent evidence streams:
- QB quality and availability.
- Offensive efficiency and consistency.
- Defensive efficiency and consistency.
- Offensive-line and defensive-front performance.
- Coaching/scheme fit and demonstrated execution.
- Roster depth and continuity.
- Injury burden and replacement quality.
- Schedule and matchup context.
- Market-implied expectations as a separate benchmark.

Use play-level efficiency (such as EPA), success rate, opponent adjustment, explosive-play rate, pressure, and other validated metrics when reliable data is available. No single statistic is sufficient. Offensive and defensive components must be shown separately because their stability and fantasy effects differ.

Early in the season, use a transparent prior from previous seasons and roster/coaching changes, then decay that prior as current-season evidence accumulates. Do not treat last year's roster or performance as current truth. Apply regression toward league average where justified.

Every team assessment should display:
- Offensive strength, defensive strength, overall football strength.
- Trend and direction since the previous update.
- Evidence coverage and category gaps.
- Injury/availability adjustment and depth resilience.
- Schedule difficulty and remaining schedule context.
- Market expectation and D.N.A.-market difference.
- Confidence range and major uncertainties.
- Key supporting and contradicting evidence.
- Model version and as-of timestamp.

The existing evidence index is a research summary, not a calibrated win probability. A separate, independently validated game model must convert team strength and matchup factors into game probabilities.

## 7. Fantasy opportunity engine: translate team context into player value

Do not use team dominance as a proxy for fantasy value. For every fantasy-relevant player, estimate opportunity and production separately.

### Opportunity dimensions
- Expected snaps, routes, route participation, target share, carries, designed touches.
- First-read/target competition, air-yard share, red-zone and goal-line share.
- Third-down, two-minute, and high-leverage role.
- Role security, depth-chart competition, coaching intent validated by deployment.
- QB and OL effects; defense and game-script effects.
- Injury contingencies and replacement-player path.
- Team pace, play volume, pass/run mix, scoring opportunities, and game totals.
- Schedule, opponent scheme, weather, and venue.
- Player efficiency and regression risk.

### Player forecast outputs
- Median projection plus floor/ceiling or percentile range.
- Expected opportunity range and role confidence.
- Probability of key role scenarios when supported by a calibrated model.
- Injury/availability risk kept separate from performance uncertainty.
- Red-zone and touchdown opportunity, not just touchdown point estimate.
- Short-term, rest-of-season, and draft-season outlooks.
- ADP/ECR value, replacement-level value, positional scarcity, roster fit, and opportunity cost.
- Evidence explaining why the forecast changed.

### Draft translation
Create a team-to-player draft map:
- Teams with strong, stable offensive environments.
- Teams with improving but uncertain QB/coaching/OL situations.
- Teams with concentrated fantasy opportunity versus committee/fragmented usage.
- Teams with defensive strengths likely to create favorable or unfavorable game scripts.
- Players gaining opportunity from departures, injuries, or scheme changes.
- Players whose public ADP has moved faster than the evidence.
- Players with strong role evidence but weak team narrative (possible value).
- Players with strong team narrative but weak individual role evidence (possible trap).

A strong NFL team can spread production across many players, reducing individual ceiling. A weaker team can produce volume for a small number of fantasy players. D.N.A. must model this explicitly.

## 8. Pregame prediction locks and postgame accountability

For each game, lock a pregame snapshot at defined cutoffs:
- Early-week baseline.
- Post-practice/injury-report update.
- Final pregame update after confirmed actives/inactives and relevant weather/market data.

Each lock stores:
- Exact data snapshot and source timestamps.
- Model/version/configuration and features used.
- Predicted game winner and probability, expected margin/total, game-script distribution.
- Team-level performance expectations.
- Player opportunity and fantasy projections.
- Confidence/uncertainty and unavailable inputs.
- Market baseline and consensus baseline at the same cutoff.
- Source claims that materially changed the forecast.

Never overwrite a locked forecast. A later correction or new report produces a new version and explains the change.

After the game:
- Compare forecast with outcome and actual usage.
- Score game probabilities (Brier/log loss), margins/totals (MAE/RMSE), player projections (MAE/RMSE and distribution coverage), rankings (rank error/correlation), and decisions (decision value).
- Separate process error, data error, model error, and random outcome variance.
- Explain misses without retroactively changing the original forecast.
- Track whether the system was wrong for a repeatable reason.
- Update source grades only after the claim's resolution and scoring rules are satisfied.

## 9. Backtesting and proof requirements

Run walk-forward, point-in-time backtests. For each historical forecast date, reconstruct only information available by that timestamp, including original publication times, injury status, depth chart, market quotes, and ADP.

Compare at minimum:
1. Core football-only model.
2. Core model plus market baseline/features.
3. Core plus storyline/team evidence.
4. Core plus source/analyst reliability.
5. Core plus hype/narrative features.
6. Full model with all eligible features.

Evaluate:
- Probability calibration and discrimination (Brier, log loss, calibration curves).
- Team outcomes (wins, margins, totals, division/playoff outcomes) with proper uncertainty.
- Player opportunity and fantasy outcomes.
- Draft value versus ADP/ECR and replacement-level baselines.
- Actual lineup/waiver/trade decision value under verified league scoring and roster settings.
- Stability by season, phase, position, team, source category, and forecast horizon.

Use season-based holdouts and rolling-origin validation; do not randomly split adjacent weeks if that leaks team/player identity or season information. Keep a final untouched holdout. Track data coverage and missingness. Use ablations to prove which features add value. Do not raise model weights because a feature sounds intelligent or performed well on one season.

A feature earns production influence only if it:
- Has reliable point-in-time data and acceptable coverage.
- Improves out-of-sample performance or decision value versus the correct baseline.
- Does not materially damage calibration or a critical subgroup.
- Has uncertainty bounds and a documented failure mode.
- Passes leakage, duplication, and tenant-isolation tests.
- Can be explained to the user.

## 10. Alerts, monitoring and user-facing experience

### Alerts
Create actionable alerts for:
- QB or key starter injury/status changes.
- Coordinator/play-caller changes or verified role changes.
- Depth-chart changes and unexpected usage.
- Major offensive-line or defensive-unit changes.
- Trade/signing/release affecting player opportunity.
- Independent corroboration or correction of a material report.
- A source making a high-impact claim with a strong or weak category-specific track record.
- Team evidence moving materially while market/ADP has not caught up.
- Hype/ADP moving materially faster than role evidence.
- Forecast confidence falling because evidence conflicts or is stale.

Alerts must state: what changed, evidence and source, confidence, affected teams/players, fantasy implications, what D.N.A. changed, and what remains uncertain. Avoid noisy alerts for repeated copies of the same story.

### D.N.A. dashboard surfaces
1. **32-Team Command Center:** sortable team profiles, strength trend, offensive/defensive components, confidence, evidence coverage.
2. **Team Storyline Timeline:** events, claims, corrections, source links, and before/after assessments.
3. **Team-to-Fantasy Opportunity Map:** players gaining/losing opportunity and why.
4. **Hype vs Reality Board:** narrative intensity, independent-source diversity, objective evidence alignment, ADP/market gap.
5. **Analyst/Outlet Scorecards:** category-specific performance, sample size, benchmarks, uncertainty, and dates.
6. **Pregame Forecast Ledger:** locked predictions and postgame audits.
7. **Draft Room Intelligence:** team environments, role security, ADP value, risk, and player-specific evidence.
8. **Explainability/Proof Center:** feature contributions, source provenance, model versions, corrections, and test results.

### User-facing language
Prefer neutral, precise statuses:
- Confirmed / attributed report / projection / opinion / rumor.
- Improving / declining / mixed / unchanged / insufficient evidence.
- Supported / partially supported / contradicted / unresolved.
- Above benchmark / near benchmark / below benchmark / insufficient sample.
- High / moderate / low confidence, with the reason.

Avoid absolute labels such as guaranteed, lock, can't miss, always wrong, or fraudulent.

## 11. Data architecture and service boundaries

Recommended logical components (implementation can be staged):
- **Source Registry:** publishers, authors, shows/products, source categories, terms and license metadata.
- **Collector/Normalizer:** permitted source ingestion, canonical URLs, timestamps, text normalization, entity extraction.
- **Claim Ledger:** immutable claims, corrections, provenance, deduplication, independent-source clusters.
- **Entity Resolution:** canonical team/player/coach/game IDs and aliases with effective dates.
- **Evidence Resolver:** verified/reported/opinion/rumor states, corroboration and contradiction graph.
- **Source Evaluator:** category/horizon scorecards, calibration, shrinkage and uncertainty.
- **Narrative Analyzer:** coverage lift, sentiment, consensus dispersion, hype gap.
- **Team Strength Engine:** opponent-adjusted football strength and trend.
- **Fantasy Opportunity Engine:** player roles, volume, distributions, and team-to-player translation.
- **Forecast Lock Service:** immutable point-in-time snapshots and model versioning.
- **Outcome Grader:** resolution rules, postgame scoring, source grading and decision-value audits.
- **Backtest Lab:** reproducible walk-forward tests and ablations.
- **Alert/Explanation API:** concise user-facing changes with source evidence.

Data governance:
- Store account-independent public evidence separately from private user league/roster data.
- Apply tenant isolation to league-specific scoring, roster recommendations, and decision logs.
- Respect provider terms, copyright, rate limits, robots/access restrictions, and data-retention rules. Prefer licensed feeds, official APIs, and link-based provenance; do not assume public visibility grants republication rights.
- Record source outages and missing data; never silently substitute stale data.
- Make every derived result reproducible from a versioned input snapshot.

## 12. Milestones and update cadence

The system follows the NFL calendar dynamically rather than assuming fixed dates:
1. Post-free-agency baseline.
2. Post-NFL Draft roster and depth-chart update.
3. OTAs/minicamp.
4. Training camp and position battles.
5. Each preseason game and verified usage update.
6. Final pre-draft / draft-room lock.
7. Weekly regular-season refresh.
8. Trade deadline and late-season role changes.
9. Playoff and offseason review.

Refresh frequency should depend on evidence importance:
- High-impact injury, transaction, or official roster news: event-driven.
- Practice/injury reports: daily during relevant windows.
- Depth charts and coaching/usage: on material change and scheduled review.
- Market/ADP: timestamped snapshots at consistent decision cutoffs.
- Team strength and player projections: after each game and material roster event.
- Source scorecards: after claims resolve, with scheduled season-level audits.

Every refresh must show freshness and stale-input warnings.

## 13. Acceptance criteria

The integrated capability is not complete until all applicable criteria pass:

### Data integrity
- All 32 teams have canonical IDs and current-season profiles.
- Every material claim has publisher, URL, publication time, capture time, claim class, and subject.
- Corrections append and preserve the original.
- Syndicated copies do not count as independent confirmations.
- Entity resolution handles aliases, trades, team changes, and same-name players.
- Stale, missing, or inaccessible data is explicit.

### Evidence and source safety
- Rumors cannot outweigh verified facts through repetition.
- Source reliability is category/horizon-specific and uncertainty-adjusted.
- Small samples display insufficient evidence.
- Analyst attribution is never inferred from a quote or headline alone.
- Contradictory evidence is preserved and shown.
- No source grade is a character judgment.

### Forecast integrity
- Pregame locks are immutable and point-in-time.
- Future data is excluded from historical features and source grades.
- Team strength and fantasy opportunity are distinct.
- Hype cannot directly trigger a team-loss prediction.
- Market, core model, and narrative-enhanced model are compared on matched outcomes.
- Calibration and decision value are both evaluated.

### Fantasy decision safety
- User league scoring and roster settings are verified before league-specific advice.
- Player role, availability, ADP/cost, replacement value, and roster fit are visible.
- Team-level strength cannot automatically elevate every player.
- Injury and role contingencies are reflected in ranges and alternatives.
- The user can inspect evidence and override the recommendation.

### Operations and security
- Public evidence and private league data are segregated.
- Source licenses/terms are reviewed before collection.
- Collection failures, duplicate events, and model drift are monitored.
- Unit, integration, regression, leakage, and tenant-isolation tests pass.
- Every displayed forecast can be reproduced from its stored snapshot.

## 14. Implementation sequence and release gates

**Phase A — Specification and data contracts**
- Finalize source, claim, evidence, team, player, forecast-lock, and outcome schemas.
- Define source taxonomy, resolution rules, and identity rules.
- Audit available public/licensed data providers and terms.

**Phase B — Evidence pipeline**
- Source registry and permitted collectors.
- Immutable claim ledger, provenance, corrections, entity resolution, deduplication.
- Contradiction and independent-source clustering.

**Phase C — Measurement**
- Source scorecards with category/horizon segmentation and shrinkage.
- Hype/coverage measurement and baseline normalization.
- Team evidence assessments and confidence reporting.

**Phase D — Football and fantasy engines**
- Team offensive/defensive strength, priors and opponent adjustment.
- Player opportunity and role stability.
- Team-to-player translation and draft-value analysis.

**Phase E — Forecast proof**
- Pregame lock service and postgame grading.
- Historical point-in-time reconstruction and walk-forward backtests.
- Baseline comparisons, ablations, and model acceptance gates.

**Phase F — Product integration**
- Dashboards, explanations, alerts, and draft-room integration.
- Connect only to verified league context and preserve league isolation.
- User override and audit trail.

**Phase G — Controlled live test**
- Shadow mode first: collect and forecast without changing recommendations.
- Compare live outputs with existing D.N.A. outputs and external baselines.
- Promote features gradually only after measured acceptance criteria.
- No automatic lineup or roster actions without explicit user authorization.

## 15. Current repository status and truth boundary

As of the current branch:
- Existing storyline and hype/source requirement documents are present.
- Pure-Python evidence-scoring and source-scoring primitives exist.
- Unit tests exist for the initial primitives.
- The latest known GitHub Actions run for commit `b27223a3393a639408a3c611f9d360116bc5d741` completed successfully.
- The current primitives are not a live news collector, persistent database, source reputation service, 32-team dashboard, or integrated draft model.
- Provider/licensing audit, collection, persistence, scheduling, forecast locks, backtesting, dashboard, and live Yahoo integration remain outstanding.
- This blueprint is a product/engineering specification; its creation does not mean those capabilities have been implemented.
- Work remains on `feature/hype-source-intelligence`. No merge or deployment is authorized.

## 16. Research design references

The design should use multiple independent performance measures rather than one ranking statistic. EPA, success rate, and opponent-adjusted efficiency answer different questions and should be treated as complementary evidence, not interchangeable metrics. See:
- NFL efficiency metric comparison: https://nflanalytic.com/explainer-epa-vs-dvoa.html
- NFL predictive-stat repeatability discussion: https://nflanalytic.com/explainer-nfl-predictive-analytics.html
- Example of a point-in-time opponent-adjusted team-rating methodology and its stated limitations: https://www.pascalinitiative.com/power-rankings/nfl/methodology/
- Example of forecast scorecards comparing Brier score, log loss, calibration, and market/base-rate benchmarks: https://fathomytics.com/nfl/models

These are methodological references, not endorsed data providers or proof that D.N.A. has achieved comparable performance. Revalidate every proposed metric and provider against D.N.A.'s own data, licensing, and out-of-sample results.
