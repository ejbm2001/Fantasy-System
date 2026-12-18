# Weekly Top-5 Priority Adds and In-Week Change Intelligence

## Permanent product requirement

Every Tuesday, D.N.A. produces a league-specific list of the five highest-priority waiver/free-agent adds for the upcoming NFL week at every position configured by that league:
- QB, RB, WR, TE, K, and D/ST.
- Include every configured IDP position when the league uses IDP.
- Do not publish a generic cross-league list as if it were available in every league.

## League and player-pool truth

1. Fetch the complete available-player pool for each connected league independently.
2. Bind every candidate to the exact league ID, season, scoring-configuration version, roster eligibility, position, canonical player identity, NFL team, upcoming opponent, and target week.
3. Preserve acquisition state: waiver, free agent, unavailable, or unknown. Unknown/unavailable players cannot appear as actionable adds.
4. A partial provider page or top-N snapshot is not a complete pool. Mark that position's ranking incomplete and explain the missing coverage.
5. Never infer availability from another league, platform-wide ownership, stale snapshots, or a different season.

## Ranking and projection requirements

Each candidate should carry:
- D.N.A. priority rank and decision-value rationale, not just a generic consensus rank.
- Projected fantasy points for the upcoming week and a reasonable range when a validated D.N.A. projection model is available.
- Projection model/version, projection timestamp, source/data snapshot, confidence and uncertainty.
- Usage/role and trend, snap/route/touch share, red-zone and high-value opportunities, coaching intent, depth-chart changes, injury/return status, offensive and defensive injury cascades, opponent matchup, defensive vulnerability/counter evidence, game script, Vegas total/spread, and weather where relevant.
- League-specific scoring conversion and roster/waiver fit.
- Upside, downside, role stability, risks, expected duration (temporary stream vs longer-term hold), and opportunity cost/drop candidates when roster truth permits.

Do not fabricate projected points or ranges. Yahoo, consensus, or external projections are benchmark inputs only and must never be mislabeled as D.N.A. output. If a validated D.N.A. projection is unavailable, show “projection unavailable” and preserve the ranking's evidence limitations. Do not force five names when fewer than five players meet the evidence and availability requirements.

## In-week change notifications

The daily D.N.A. operations run monitors the Tuesday shortlist and the wider available pool for material changes:
- Injury, practice participation, confirmed inactive/return, suspension, activation.
- Trades, signings, releases, depth-chart promotions, coaching/play-calling or personnel changes.
- Snap, route, target, carry, red-zone and goal-line usage trends.
- Matchup, opponent defensive vulnerability/counter, weather, game totals/spreads.
- Updated validated projections, model version, confidence or availability/acquisition state.

Notify only when a change materially affects availability, projected points/range, priority rank, or add/drop recommendation. Each alert must show previous vs current value, source and retrieval timestamp, why it changed, confidence, league affected, and recommended action. State when no material changes are found; avoid repetitive noise. A daily check is not continuous or guaranteed pre-kickoff monitoring.

## Safety, audit, and execution limits

- Maintain strict league isolation and scoring-specific projections.
- Distinguish verified facts, model projections, assumptions, and unknowns.
- Unknown or stale player identity, pool completeness, scoring, roster eligibility, status, or projection evidence blocks or qualifies the affected ranking.
- No waiver claims, roster changes, or other transactions without explicit user authorization.
- Log the Tuesday snapshot and each material revision so later accuracy/calibration can be measured.
- This document and scheduled task are requirements/instructions; they do not prove that a full-pool adapter, validated D.N.A. weekly projection model, live change feed, or continuous notification infrastructure is implemented.
