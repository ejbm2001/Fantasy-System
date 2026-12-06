# D.N.A. Recommendation Explanation Contract

## Scope

Every start/sit and waiver recommendation captured by the API must include a balanced explanation. The report is saved inside the immutable decision evidence snapshot and returned to the authenticated caller. Missing required factors or missing waiver-wire review blocks capture.

The explanation builder consumes supplied evidence. It is not itself a live NFL, weather, league-provider, or transaction collector.

## Required evidence for start/sit

- Player usage and opportunity: snaps, routes, targets, carries, red-zone work and role changes.
- Opponent defense: positional matchup, coverage, pressure, run defense, red-zone performance and relevant personnel.
- Offensive availability: quarterback, offensive line and key skill-position teammates.
- Defensive availability: opposing front seven, linebackers, corners and safeties.
- League context: scoring/roster settings, standings, playoff position, seed, bye and lineup needs.
- Waiver candidates and recent waiver activity: alternatives available in this exact league and relevant add/drop activity.
- Schedule and coaching/game environment: upcoming opponent, pace, likely script and usage tendencies.
- Lineup fit and game script.
- Stadium weather when relevant: roof/indoor status, wind/gusts, precipitation and temperature.

## Additional waiver requirements

Waiver recommendations also require roster fit, add/drop value (including the suggested drop), and short-/long-term outlook. The report must compare the recommendation with at least one alternative, including a hold/no-move option where appropriate. Temporary and permanent intent and the selected evaluation horizon remain in the immutable waiver decision snapshot.

## Evidence semantics

Each evidence item records a category, finding, impact (advantage, disadvantage, neutral), status (verified, projected, assumption, unknown), optional confidence and relevance. All non-unknown claims require a source and timezone-aware retrieval timestamp. Category-specific freshness limits apply (including 15 minutes for waiver pool/activity, 30 minutes for availability, two hours for weather, and seven days for league context/schedule); future-dated or stale evidence blocks readiness. Unknown claims must be neutral; they cannot be represented as an advantage. The report keeps advantages, disadvantages, neutral context and unknowns separate.

If no disadvantage is identified, the caller must explicitly state that and provide a reason. This prevents an empty risks section from silently implying a risk-free decision.

## Fail-closed behavior

- Every required category must be present. A category may be explicitly unknown, but it cannot be silently omitted.
- Non-unknown evidence must be sourced and timestamped; stale/future-dated evidence blocks readiness.
- Waiver candidate availability and waiver activity must both have been reviewed.
- A start/sit endpoint accepts only start_sit explanations; a waiver endpoint accepts only waiver explanations.
- Incomplete explanations return HTTP 422 and are not recorded as decisions.
- The immutable decision evidence snapshot stores the explanation report alongside the original evidence snapshot.
- The API returns the report so the caller can display the why, advantages, disadvantages, alternatives and missing/unknown context.

## Current implementation boundary

The API currently has start/sit and waiver decision-capture endpoints. This change enforces explanations at those capture boundaries. Trade, ranking, defense and kicker recommendation types are represented in the explanation contract for later API integration.

No live NFL injury, depth-chart, opponent matchup, weather, waiver-pool or transaction feed is activated by this change. A connected provider and refresh timestamp are required before any such fact can be described as current. Continuous monitoring must not be claimed until scheduling, credentials, provider rate limits, retries, tenant isolation and freshness checks are implemented and tested.

## Tests

The automated suite covers balanced pros/cons, explicit unknowns, source/timestamp requirements, category completeness, waiver review requirements, waiver-specific factors, and persisted/returned reports on start/sit and waiver capture.
