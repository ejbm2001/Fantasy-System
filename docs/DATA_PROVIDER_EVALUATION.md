# D.N.A. NFL Data Provider Evaluation

**Purpose:** Select reliable, supportable sources for proactive injury, transaction, depth-chart, usage, matchup, and market intelligence.
**Decision status:** SportsDataIO selected as the planned primary structured NFL provider; official NFL/team reporting is the corroboration layer; Sportradar is the conditional secondary option. No vendor has been purchased or connected.

## Candidate sources

| Provider | Relevant documented coverage | Integration considerations |
|---|---|---|
| SportsDataIO NFL API | Injuries, depth charts, dated transactions, player/team data, game odds, player props, weather, snap counts, and advanced stats | Broadest single-provider fit for D.N.A.'s event + opportunity + market requirements. API-key authentication. Its documentation states the free trial is limited to UEFA Champions League data, so NFL access requires a separate commercial arrangement. |
| Sportradar NFL API | Weekly injuries with practice status, weekly depth charts, daily transactions, rosters, player profiles, and statistics | Strong structured NFL coverage and explicit NFL-specific feeds. Authentication required; confirm commercial access level, rights, update cadence, and retention terms before integration. |
| NFL Data Exchange documentation | Lists services for schedules, clubs, injury data, standings, rosters, and game depth charts | Potential official-source avenue. The published technical document is not sufficient evidence that an unrestricted public API or commercial redistribution right is available. Confirm access and terms directly. |
| Official team/NFL reports | Team-issued injury/practice reports, transactions, roster announcements, and inactive announcements | Best used as high-authority corroboration for material status changes. Availability and formats vary; scraping must respect terms and robots/access policies. |

## Documentation reviewed

- [SportsDataIO NFL API documentation](https://sportsdata.io/developers/api-documentation/nfl)
- [SportsDataIO NFL data coverage](https://sportsdata.io/developers/coverages/nfl)
- [SportsDataIO NFL API overview](https://sportsdata.io/nfl-api)
- [Sportradar NFL overview](https://developer.sportradar.com/football/reference/nfl-overview)
- [Sportradar weekly injuries](https://developer.sportradar.com/football/reference/nfl-weekly-injuries)
- [Sportradar weekly depth charts](https://developer.sportradar.com/football/reference/nfl-weekly-depth-charts)
- [Sportradar daily transactions](https://developer.sportradar.com/football/reference/nfl-daily-transactions)
- [NFL Data Exchange technical document](https://www.nflgsis.com/gsis/Documentation/NFL%20Data%20Exchange.pdf)

## Recommended integration strategy

1. Use a structured NFL data provider as the operational feed for injuries, depth charts, transactions, rosters, and usage.
2. Corroborate high-impact player status and transaction claims against official NFL/team reporting whenever available.
3. Add a second independent provider for conflict detection and resilience if the economics and data rights support it.
4. Treat Vegas lines, props, and other market data as supplementary evidence, never as the sole basis for a fantasy decision.
5. Preserve provider source, retrieval timestamp, source record ID, raw payload reference where permitted, and normalized claim status.
6. Enforce provider licensing, permitted storage/redistribution, rate limits, and deletion requirements before production use.

## Current engineering readiness

The repository now has:
- A provider-neutral `NFLDataAdapter` contract.
- A common normalized event/evidence schema.
- A configurable HTTPS JSON adapter with runtime-injected secrets.
- SportsDataIO documented endpoint URL builders for injuries, all depth charts, and dated transactions, plus an adapter factory using the documented `Ocp-Apim-Subscription-Key` header. Field mappings remain configurable pending authorized sample-payload contract tests.
- Freshness, duplicate, and conflicting-source handling.
- Automated tests using mocked provider responses.

The repository does **not** yet contain:
- Verified SportsDataIO field mappings from an authorized NFL subscription response.
- API credentials or a live provider connection.
- Verified commercial data rights.
- Scheduled production polling or operational alerting.

## Decision gate

Before live integration, confirm SportsDataIO commercial access level, allowed data use/retention, and provision credentials through the deployment secret manager. Never commit API keys to source control. Official team/NFL corroboration sources also require an approved source inventory and access/retention review. Sportradar remains a fallback only if a second-provider contract is justified.
