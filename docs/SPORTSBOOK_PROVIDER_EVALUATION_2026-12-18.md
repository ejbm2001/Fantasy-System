# Sportsbook Data Provider Evaluation — 2026-12-18

## Decision

Preferred architecture:
1. SportsDataIO as the primary NFL odds, line-movement, player-prop, and sportsbook-split candidate.
2. Sportradar Betting Splits v3 as an optional independent aggregated money-share/ticket-share cross-check.
3. The Odds API as an alternate historical/current odds and player-prop source, not a source of betting-split percentages.

This is a technical shortlist, not a purchase, contract, credential, or provider-activation decision.

## Provider comparison

| Capability | SportsDataIO | Sportradar Betting Splits v3 | The Odds API |
|---|---|---|---|
| NFL game odds | Yes | Splits product, not primary odds feed | Yes |
| Opening/current/closing lines and movement | Yes, documented | Split snapshots/movement; separate odds feed needed | Current odds and historical snapshots |
| Over/under and spread | Yes | Yes, through split outcomes | Yes |
| Money percentage and ticket percentage | Yes, where published | Yes, aggregated across 150+ bookmakers | Not documented |
| Exact total dollars wagered | Not shown in public field dictionary | Not documented as an exposed field | Not documented |
| NFL player props | Yes, sportsbook-group access | Split coverage depends on market/product entitlement | Yes, event-by-event for supported markets/books |
| Historical odds | Historical odds and line movement | Split history limited to prior 200 days | Featured odds snapshots from 2020; additional markets/props from 2023 |
| Main limitation | NFL access requires appropriate paid entitlement; free trial coverage is limited | Sales entitlement; aggregated data; raw bet counts cannot be exposed to end users | No documented money/ticket splits; paid historical usage |

## Evidence and source notes

### SportsDataIO

- NFL Odds API documents normalized sportsbook odds, opening/closing lines, price changes, props and futures.
- NFL API documentation describes Betting Splits as Money Percentage and Bet Percentage for each outcome. The data dictionary names these fields as percentages, not dollar amounts.
- Betting Splits are available for moneyline, spread and total where sportsbooks publish the data. Updates are documented at 15-minute intervals for the splits endpoints.
- NFL player props are available by game and sportsbook group; the documented call interval is one minute for the player-prop endpoint.
- The published free trial is limited to UEFA Champions League data; NFL access requires a separate sales-enabled subscription/entitlement.
- Historical-data documentation cautions that betting-split history may only retain closing lines rather than every intermediate split update. Confirm actual historical depth for the intended NFL package before relying on it for model training.

### Sportradar Betting Splits v3

- Product documentation describes real-time NFL betting splits aggregated from more than 150 bookmakers.
- It provides bet/ticket percentage and money/stake percentage, not a documented total-dollar-handle field.
- Its FAQ says the number of bets may be used internally but cannot be exposed raw to end users.
- The FAQ describes 200 days of betting-split history and requires sales contact for trial access.

### The Odds API

- NFL odds documentation includes moneyline, spreads and totals across supported bookmakers.
- NFL player props are supported through event-specific odds requests for available markets and bookmakers.
- Historical featured-market snapshots begin in 2020; additional markets, including player props, begin in 2023. Historical access requires a paid usage plan.
- Public documentation describes odds and prices, not betting ticket or money-percentage splits.

## Dollar-handle rule

D.N.A. must not infer total dollars wagered from money percentage, ticket percentage, odds movement, or ticket counts.

A provider's MoneyPercentage/StakePercentage means a share of the money represented by that provider's dataset; it is not the total dollar handle. Exact dollars remain unavailable unless a contracted provider explicitly supplies a market-level total handle amount and defines its population, sportsbook coverage, currency, and time window.

If a verified market-level total is later available, D.N.A. may calculate side-level dollar estimates by multiplying the market total by the side's money percentage. These must be labeled as derived estimates and retain the source and calculation basis.

## Integration gates

Before activating any feed, obtain and validate:
- An NFL-specific sample response for game totals, spreads, moneyline, money percentage, ticket percentage and player props.
- Field definitions, timestamp semantics, update intervals, historical retention and correction policy.
- Exact sportsbook coverage and whether each split is single-book or aggregated.
- Whether the provider supplies true total dollar handle, and the represented wager population.
- Licensing and permitted display/storage/backtesting rights.
- Cost, quotas, rate limits, SLA, outage behavior and credential handling.

No production weights may be assigned to market signals until point-in-time historical backtesting demonstrates incremental value over D.N.A.'s independent baseline.
