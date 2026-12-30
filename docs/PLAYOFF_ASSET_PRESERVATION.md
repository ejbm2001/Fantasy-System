# Playoff Asset Preservation & Transaction Timing

## Purpose
D.N.A. must treat playoff roster moves as opponent-aware, multi-week asset allocation—not as a simple instruction to drop the lowest-projected bench player. A player such as a useful defense can retain value on the user's roster and can become an opponent's lineup upgrade if released too early.

## Mandatory decision order
1. Verify the exact league, roster, complete available-player pool, scoring, waiver rules, transaction cutoffs and provider capabilities.
2. Rank the available pool first and compare the best candidates against every eligible starter and bench player.
3. Identify the proposed drop asset's remaining-week value, future playoff value, positional scarcity, schedule utility and handcuff/contingency value.
4. Inspect all opponent rosters and verified positional needs. Estimate the player's likely value to each opponent if released. Do not assume an opponent will claim the player; use sourced claim probabilities or explicitly mark the estimate unknown.
5. Check whether the provider supports conditional waiver claims with a drop designation. Prefer conditional claims that preserve the current asset until the claim succeeds.
6. If no conditional claim is supported, calculate the latest safe drop time from the earliest of the acquisition deadline, transaction cutoff, target kickoff, and any roster-asset lock, less a safety buffer.
7. Compare the cost of waiting (chance the target is claimed or becomes unavailable) with the value of retaining the player and denying the opponent an upgrade.
8. Recheck target availability, opponent rosters and transaction rules immediately before the recommended drop time.
9. Present the add/drop sequence, fallback targets, deadline, expected gains/losses, uncertainty and rationale. Never execute a transaction without explicit user authorization.

## Decision policy
- **Open roster spot:** add without dropping a useful asset.
- **Conditional waiver/drop supported:** submit the claim with a conditional drop; retain the player unless the claim succeeds.
- **No conditional drop:** preserve the asset until the latest safe point when retention value and opponent-denial value exceed modeled acquisition-loss risk.
- **Drop now:** only when the target is confirmed available and the modeled cost of waiting exceeds both the retained asset value and opponent-denial value, or when a hard provider deadline makes waiting unsafe.
- **Opponent use:** prioritize preservation when a verified opponent has a positional need and the released player would materially improve that opponent's lineup or playoff probability.
- **Unknown opponent state:** do not invent opponent demand; report uncertainty and use conservative asset-preservation assumptions.
- **Do not drop:** a player solely because their one-week projection is the lowest on the roster. Account for future playoff weeks and contingency value.
- **No speculative blocking:** do not retain a player only to block an opponent if doing so materially harms the user's own lineup and the denial value is unsupported.

## Required output
Every playoff transaction recommendation must include:
- Best available targets and roster comparisons.
- Proposed drop and all alternatives.
- Player's value to the user over remaining playoff weeks.
- Verified opponent teams that could use the player and expected opponent gain.
- Claim/acquisition risk and confidence.
- Conditional-drop capability.
- Latest safe transaction time and relevant game lock.
- Recheck instruction and fallback target.
- Explicit statement that no transaction was executed.

## Implementation boundary
`dna/playoff_asset_preservation.py` provides a deterministic, provider-neutral timing evaluator. It consumes verified values and league/provider timing inputs; it does not fetch live provider data, infer unobserved opponent intent, execute a transaction, or replace the full waiver and lineup optimizer. The targeted tests cover open roster spots, opponent denial value, wait-versus-drop decisions, conditional claims, protected assets, unverified opponent needs, timestamps and expired deadlines. Provider integration and end-to-end orchestration remain separate acceptance requirements.
