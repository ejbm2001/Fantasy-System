# D.N.A. NFL Data Provider Evaluation

Reviewed: 2026-12-17

## Objective
Remove the dependency on SportsDataIO as the only possible NFL data source while Yahoo approval is pending. Evaluate providers separately for prototype and commercial production use.

No provider is approved for production by this document. No subscription or paid commitment is authorized. Never put credentials in source control.

## Current blockers
- Yahoo Fantasy Sports API entitlement is not approved. Continue provider-independent synthetic/API acceptance; do not claim live Yahoo league integration.
- SportsDataIO NFL feed access is not active. Its public free-trial documentation limits trial access to UEFA Champions League; NFL requires suitable subscription.
- No live NFL projection/schedule feed is active or confirmed.
- nflverse player-week CSV data alone does not establish per-game finality or correction settlement.
- An API key or successful HTTP response does not prove commercial redistribution rights or adequate accuracy.

## Candidate shortlist (research only)

### 1. GridIron Data — first prototype candidate
Public site advertises:
- Free: 250 requests/month, no credit card; player lookup, current-week projections and prior-week box scores.
- Basic: $9/month or $59/year; broader weekly/season data, stats, snaps, news, matchups and schedule.
- Pro: $29/month or $249/year; adds props, defense-vs-position, betting lines, per-stat projections and injury-change feed/webhooks.
- Pro + Commercial: $49/month or $490/year; advertised commercial license, subject to confirming exact terms and use case.

Potential strength: fantasy-specific projections and relevant usage/injury fields with low-friction prototype access.
Risks/questions: independently validate provenance, historical revisions, player identity stability, projection timestamps, injury freshness, uptime, API limits, scoring formats, rights to display/derive/cache data, and final-game status. Free/Basic/Pro must not be assumed to permit commercial use.

Sources:
- https://www.gridirondata.com/
- https://www.gridirondata.com/pages/docs.html

### 2. MySportsFeeds — broader-feed alternative
Public pricing advertises NFL commercial CORE/non-live from $39/month and personal/private NFL CORE/non-live from $5/month, with separate STATS, DETAILS, DFS, ODDS and PROJECTIONS add-ons. It advertises access levels from non-live to near-real-time.

Potential strength: broad feed catalog including schedules, scores, boxscores, play-by-play, injuries, odds and projections.
Risks/questions: add-on costs and live/near-live pricing; exact NFL coverage; player projection availability; update latency; rights; correction/finality guarantees.

Sources:
- https://www.mysportsfeeds.com/feed-pricing/
- https://www.mysportsfeeds.com/data-feeds/
- https://www.mysportsfeeds.com/faq/

### 3. Statyx — NFL stats and odds alternative
Public site advertises free NFL endpoints for teams, players, schedules, standings and injuries; Pro at $24.99/month per sport for full boxscores, advanced stats and live odds; All-Access at $89.99/month for projections and additional engines. Its site says paid plans permit display in a commercial app/site, subject to restrictions against raw-feed resale.

Potential strength: stable IDs across endpoints and published tiers.
Risks/questions: weekly fantasy projections appear to require All-Access; validate actual endpoint coverage, data sources, freshness, game-final status, correction policy, service levels and license scope.

Source:
- https://api.statyx.io/nfl-api

### 4. Tank01 via RapidAPI — live-data comparison candidate
Public listing advertises live in-game stats, schedules, rosters, injuries, fantasy projections, news and odds, with free and paid tiers.

Potential strength: broad live-game coverage and low-cost initial evaluation.
Risks/questions: confirm API terms and upstream rights, commercial use, rate limits, provenance, stability, final status/corrections, and exact fantasy projection coverage.

Source:
- https://rapidapi.com/tank01/api/tank01-nfl-live-in-game-real-time-statistics-nfl/details

### 5. SportsDataIO — benchmark, not sole dependency
NFL coverage advertises schedules, rosters, injuries, weather, odds, weekly fantasy projections, live stats and postgame data. Public free-trial documentation says trial access is limited to UEFA Champions League; NFL access requires an appropriate subscription. Commercial access is sales/subscription based.

Sources:
- https://sportsdata.io/nfl-api
- https://sportsdata.io/developers/api-documentation/nfl
- https://sportsdata.io/developers/coverages/nfl

## D.N.A. evaluation gates

1. **Entitlement and licensing**
   - Written confirmation of testing rights and commercial app display/use rights.
   - Confirm caching, derived data, user-facing redistribution, retention and attribution requirements.
   - No subscription purchase without user approval.

2. **Coverage**
   - NFL player/team/game IDs and reliable crosswalks.
   - Current rosters, depth charts, injuries and transaction events.
   - Weekly player projections and required scoring formats, or sufficient raw evidence for D.N.A.'s own model.
   - Schedules, authoritative kickoff timestamps, weather and game status.
   - Odds/lines where licensed and available.

3. **Freshness and provenance**
   - Source timestamp, retrieval timestamp, timezone, event/week/season, data version and status.
   - Documented update cadence and rate limits.
   - Detect stale, missing, conflicting and revised records; fail closed.

4. **Accuracy and stability**
   - Backtest on held-out historical periods without leakage.
   - Compare projections by position, scoring format and horizon.
   - Measure MAE/RMSE, calibration, coverage and revision behavior.
   - Validate player identity/team changes.
   - Monitor uptime, errors, latency and outages.

5. **Results finality**
   - Require per-game final status or an independently verified authoritative result source.
   - Support stat corrections and controlled re-scoring/versioning.
   - Never infer finality from a populated weekly CSV or completed clock alone.

## Recommended architecture
Implement a provider-neutral adapter contract; do not couple decision logic to one vendor. Normalize canonical player, team, game, injury, transaction, projection, odds and result records while preserving raw-source provenance and timestamps.

Use separate source roles:
- Primary evidence source for each data family.
- Independent verification source for critical facts/results.
- Optional consensus source for projection/market comparisons.

Do not blend provider projections as independent evidence without measuring source/model dependence.

## Immediate next actions
- [ ] Keep synthetic/API acceptance moving.
- [ ] Inspect existing NFL ingestion and source-registry contracts before implementing an adapter.
- [ ] Define provider-neutral contract and contract tests.
- [ ] Obtain free/test credentials only after user accepts provider terms.
- [ ] Run read-only sample requests and record payloads, latency, coverage and timestamps.
- [ ] Compare candidates on the same player/game/week sample.
- [ ] Confirm written commercial rights before production selection.
- [ ] Keep Yahoo integration separately gated; provider choice does not replace Yahoo approval or verified league settings.

## Provisional decision
Prototype evaluation order: GridIron Data → MySportsFeeds → Statyx → Tank01, with SportsDataIO retained as a benchmark. This is a research priority, not a final quality ranking. No vendor has passed D.N.A.'s entitlement, accuracy, freshness, finality and resilience gates.

## Safety and release boundaries
- No paid plan, contract or vendor commitment is authorized.
- No secrets in Git or logs.
- No production deployment, merge, or real league write actions.
- Synthetic fixtures remain labeled and excluded from live accuracy metrics.
- Never claim real-world forecast accuracy without pre-kickoff predictions and independently sourced outcomes.
