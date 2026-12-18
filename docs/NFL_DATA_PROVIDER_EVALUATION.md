# D.N.A. NFL Data Provider Evaluation

Reviewed: 2026-12-17 (provider documentation rechecked)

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
- Free: 250 requests/month at 10/minute; player lookup, current-week projections and last completed week's box scores. No credit card.
- Basic: $9/month or $59/year; 5,000 requests/month; other weeks, historical stats/snaps, news and schedule.
- Pro: $29/month or $249/year; 50,000 requests/month; props, defense-vs-position, betting lines, per-stat projections, depth charts, inactives and injury-change feed/webhooks.
- Pro + Commercial: $49/month or $490/year; advertised commercial license for GridIron's own projections, subject to confirming exact terms and permitted use.
- Documentation says consensus projections/stats refresh daily; injury status is checked frequently (about every two minutes during daytime ET); schedule and betting lines have their own update cadence. Do not treat these feeds as uniformly real-time.
- Important distinction: the vendor's own `gridiron_projection` is separately identified and may be displayed under Pro + Commercial with attribution; its `projected_points` consensus feed is not described as the same licensable model output. Confirm rights for every field and derived display.

Potential strength: the free tier enables a no-cost, read-only current-week projection/player identity smoke test. Stable crosswalk fields are advertised (ESPN, GSIS, PFR and other IDs). The docs explicitly distinguish weekly projections from prorated season estimates and expose a projection_source field.
Risks/questions: free tier does not provide schedule, other-week history, injury-change feed, depth charts or inactives. Projection/stat refresh is documented as daily, so it may not meet D.N.A.'s intraday projection-update needs. Independently validate provenance, historical revisions, player identity stability, timestamps, injury freshness, uptime, API limits, scoring formats, rights to display/derive/cache data, and final-game status. Free/Basic/Pro must not be assumed to permit commercial use.

Sources:
- https://www.gridirondata.com/
- https://www.gridirondata.com/pages/docs.html (rechecked 2026-12-17; includes plan gates, update cadence, player ID crosswalks, projection_source and explicit game status)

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

## Adapter contract implementation
A first provider-neutral contract exists on the research branch in `app/services/nfl_provider_contract.py`, with contract tests in `tests/test_nfl_provider_contract.py`. It defines declared coverage capabilities, normalized player projections, normalized game records, and a structural read-only adapter protocol. It rejects mismatched season/week record scope, unsupported scoring/season types, naive timestamps, publication timestamps later than retrieval, and a `final` game without scores plus explicit finality verification. CI verified this contract as part of the full suite on commit `8564348d55ed27f0a1d14bc7a1b46d9c0ed14781`: Python 3.11 and 3.12 each reported 706 passed, 8 skipped, 4 subtests passed; Ruff lint/format checks passed; dependency audit and PostgreSQL immutability/backup-restore job passed. A GridIron read-only projections adapter and guarded ingestion bridge are implemented on the research branch. The adapter supports weekly regular-season projections only; it does not claim schedule, injury, transaction, results, finality, or correction authority. Its projection record IDs are revision-specific (derived from provider publication time, model version, and scoring format), while repeat retrievals of the same revision are idempotent. The bridge preserves provider publication/retrieval timestamps and model version, labels model output as inferred, and calls the existing guarded ingestion path. Revision/replay protections and the subsequent atomic-batch rollback safeguard passed full CI on commit `515ad3582a91bb6803c6419ba989defe822dc8a5` (Python 3.11, Python 3.12, PostgreSQL immutability/backup-restore, and dependency audit).

## Recommended architecture
Keep the provider-neutral adapter contract separate from vendor adapters; do not couple decision logic to one vendor. Normalize canonical player, team, game, injury, transaction, projection, odds and result records while preserving raw-source provenance and timestamps.

Use separate source roles:
- Primary evidence source for each data family.
- Independent verification source for critical facts/results.
- Optional consensus source for projection/market comparisons.

Do not blend provider projections as independent evidence without measuring source/model dependence.

## Immediate next actions
- [ ] Keep synthetic/API acceptance moving.
- [x] Inspect existing NFL ingestion and source-registry contracts: GridIron client is kept separate from `ingest_nfl_claim`; source registration is explicit and disabled by default.
- [x] Define initial provider-neutral projection/game contract and contract tests (CI-verified on commit `8564348d55ed27f0a1d14bc7a1b46d9c0ed14781`).
- [ ] Obtain free/test credentials only after user accepts provider terms. No credentials are configured or available to this work.
- [ ] Run read-only sample requests and record payloads, latency, coverage and timestamps. The bounded GridIron HTTP client and mocked transport tests are implemented; no real request has been made.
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

## GridIron read-only client checkpoint

The research branch now contains `app/services/gridiron_data_api.py` and
`tests/test_gridiron_data_api.py`. The client is intentionally narrow:
- Sends the key only in the documented `x-api-key` header.
- Fetches one explicitly scoped week/season/scoring combination.
- Requests `source=gridiron` rather than the vendor's consensus `projected_points`
  field, which the provider documents as internal-benchmark only.
- Uses bounded retries for rate limits/transient HTTP errors, a strict response
  envelope check, no redirects, and sanitized errors that omit response bodies.
- Does not create player crosswalks, write evidence, register/enable a source,
  or assert that a response is licensed for user display.

The existing integration point is `ingest_nfl_claim` in
`app/services/nfl_ingestion.py`; it requires an enabled source, category
authorization, known canonical player identity, freshness and structured
projection scope. `register_source` in `app/db/repositories.py` defaults
sources to disabled. The existing SportsDataIO adapter is a separate,
provider-specific implementation and must not be copied blindly.

GridIron's published endpoint does not provide a verified schedule/game-finality
feed on the free tier. Therefore this client is a projection transport only, not
a complete implementation of `NFLProviderAdapter`; it cannot by itself satisfy
pre-kickoff capture or independent result settlement. Player IDs are vendor
name keys, so a verified ESPN/GSIS/PFR crosswalk must be resolved explicitly
before evidence ingestion. The vendor's own projections require its stated
Pro + Commercial license for user-facing display. No commercial license or paid
plan has been purchased or assumed.

Implementation status: client and mocked tests are implemented and CI-verified on the research branch. No API key, real HTTP call, provider entitlement, player crosswalk, source activation, or production use has been verified.


## Guarded GridIron projection ingestion bridge

The research branch now contains `app/services/gridiron_ingestion.py`, which maps normalized GridIron projections into the existing `ingest_nfl_claim` entrypoint. It does not fetch data, register a source, or enable a source. A caller must explicitly register/enable `gridiron` for the `projection` category. Claims are marked `inferred`, since a vendor model projection is not a verified fact.

The bridge preserves season/season type/week, scoring format, projected points, publication timestamp, retrieval timestamp, kickoff, and model version in the persisted structured evidence value. The ingestion validator checks timestamp awareness and rejects publication times later than retrieval. It also retains the existing canonical-player, source authorization, freshness, and replay checks. Tests cover successful persistence and provenance, disabled source, unauthorized category, unknown player, and stale retrieval time.

This remains a synthetic/test integration checkpoint. No live GridIron key or payload is configured, no provider source is enabled, and no commercial license has been confirmed. The guarded bridge and its atomic-batch rollback regression test passed CI on commit `515ad3582a91bb6803c6419ba989defe822dc8a5`.


### Projection revision and replay semantics

A provider's weekly player projection can be revised multiple times before kickoff. The adapter therefore derives a deterministic provider record ID from the player/week scope plus the provider publication timestamp, model version, and scoring format. A changed publication revision receives a new evidence row; a repeat retrieval of the same revision retains the original row and its first retrieval timestamp. Reusing the same revision identity with altered projection content is rejected. Retrieval time is audit metadata and does not by itself constitute a changed provider payload.

The revision-identity, scoring-specific record IDs, replay protection, and atomic-batch rollback changes are CI-verified on commit `515ad3582a91bb6803c6419ba989defe822dc8a5`. Workflow run `50196688261` passed Python 3.11, Python 3.12, PostgreSQL immutability/backup-restore, and dependency audit. The rollback test confirms that a later invalid record leaves no partial evidence rows and that the caller's outer session remains usable.

## Provider-neutral injury and transaction contracts

The provider-neutral contract now also defines normalized player availability/injury
snapshots and player transaction events. Both retain provider record IDs and explicit
publication/retrieval timestamps; availability additionally supports practice status
and expected return timestamps. Transaction records normalize event type, source state,
and NFL team transitions, and validate that a trade identifies two distinct teams.

These models are validation contracts only. They do not claim GridIron coverage, fetch
provider data, activate a source, or write evidence. Reported/rumored/unknown transaction
states remain distinct from completed events; only the existing guarded ingestion
normalization can authorize a completed transaction claim. Provider capabilities remain
false until real endpoint coverage and provenance are independently checked.

Implementation and tests are committed on
`research/gridiron-ingestion-bridge-2026-12-17` at
`acdfab1a010eeff24964b216403dd68215c0325b`; full CI is pending.

