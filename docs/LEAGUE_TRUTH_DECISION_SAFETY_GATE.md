# D.N.A. League Truth & Decision Safety Gate

Status: specification and acceptance criteria; not an implementation-complete claim.
Branch: `feature/league-truth-decision-safety-gate-2026-12-18`
Date: 2026-12-18

## Purpose

Prevent a recommendation from being issued when its league, team, roster, player availability, transaction state, or current football evidence is stale, mismatched, incomplete, or inferred. A confident answer is not a substitute for verified inputs. The gate must fail closed.

## Non-negotiable decision contract

Before any consequential recommendation (start/sit, add/drop, waiver, trade, lineup optimization, playoff/championship strategy):

1. Resolve the exact provider, sport, league ID, season, user-owned team ID, and team name from the authenticated session. Never infer a league or team from a remembered roster or a team nickname alone.
2. Read the selected league's current settings and scoring. Preserve the provider's raw values and the normalized interpretation; unknown fields remain unknown.
3. Read the selected user's current roster from that exact league/team. Require a complete successful provider response, including current player identities, positions, lineup slots, eligibility, reserve/IR status, and provider retrieval timestamp.
4. For adds/drops, read the live available-player pool from the same league, including acquisition state (free agent vs waivers), waiver date/priority or FAAB when supplied, roster capacity, and any available drop/lock restrictions. A global ownership percentage is never league availability.
5. For matchup or playoff recommendations, read the relevant current matchup, standings/seeds, opponent roster and relevant bench depth, and remaining schedule. Do not substitute an old standings snapshot or another team's roster.
6. Refresh current NFL evidence for every player materially affecting the recommendation: team assignment, transaction, injury/practice designation, active/inactive status, depth-chart role, workload/usage, opponent, game schedule, weather and market inputs when relevant. Use source timestamps and distinguish official reporting from projections and analyst opinion.
7. Build a decision-scoped evidence snapshot with source IDs, retrieval/availability times, confidence, status, and explicit missing/conflicting fields. Attach a deterministic snapshot ID to the decision record.
8. Run an independent consistency pass: league/team identity, roster membership, eligibility, acquisition state, player status, opponent context, and proposed transaction/drop candidate must all agree with the same league snapshot.
9. If any required item is missing, stale, conflicting, incomplete, or from the wrong league/team/season, return BLOCKED with exact reasons and request only the minimum missing input. Do not issue a player recommendation or a tentative add/drop name.
10. Never execute a roster transaction, merge code, or deploy without explicit user authorization.

## Evidence classes shown in every decision

- PROVIDER-VERIFIED: facts returned by the selected league provider, with league/team identity and retrieval timestamp.
- CURRENT EXTERNAL REPORTING: official team/league reports and reliable beat reporting, with published and retrieved timestamps.
- EXPERT PROJECTION: third-party rankings/projections, with source and update time.
- D.N.A. INFERENCE: model-derived interpretation, explicitly labeled and linked to its supporting inputs.
- UNKNOWN / CONFLICT: missing, stale, contradictory, or unavailable evidence. These fields cannot silently become facts.

## League isolation and identity firewall

- Every read and cache key must include authenticated owner, provider, sport, provider league ID, season, and provider team ID where team-scoped.
- Return of the Masters / BRUNO BOYS and House of Pain / Orange Crush are separate data domains. No roster, standings, waiver, matchup, or player-ownership fact may cross the league boundary.
- Never use a default team when the provider response can be scoped explicitly to the user's team.
- A player name is not a stable identity. Use provider player ID plus canonical player ID and verify team/position identity.
- User corrections trigger a fresh provider read; they do not get patched into the roster as an assumed fact.

## Freshness policy

Freshness limits must be centrally configured by evidence category and decision type, not hard-coded ad hoc in a recommendation. Initial maximum-age targets for review:
- Current roster and available-player pool: 15 minutes for an actionable add/drop decision.
- Matchup, standings, waiver priority, and opponent roster: 60 minutes for matchup/playoff decisions.
- League scoring and roster configuration: 24 hours, and re-read after any detected settings change.
- Injury, practice, transaction, depth-chart, and active/inactive reporting: 15 minutes on game day; 60 minutes otherwise, with immediate refresh when a new report is detected.
- Schedule, kickoff, weather, sportsbook lines/market splits, and expert rankings: category-specific source timestamps; refresh close to kickoff and never treat undated content as current.

These are proposed initial thresholds. They require tests and configuration review before being treated as production policy. Provider retrieval time alone does not prove that the underlying source data itself is current.

## Transaction-specific guard

For every proposed add/drop:
- Confirm the incoming player is actually in the selected league's current available-player response.
- Confirm the player's provider-reported acquisition state. If unknown, do not call them a free agent or promise immediate availability.
- Confirm the proposed outgoing player is on the user's current roster and the provider permits the move; an editability flag alone is not proof that a move is legal.
- Compare the incoming player with the outgoing player using the league's scoring, role, health, schedule, playoff weeks, and the user's actual starting lineup/bench.
- Re-evaluate roster-slot limits, IR/reserve constraints, waiver timing/priority, and the opponent's potential use of the player.
- If the move is not clearly better under the user's championship objective, say HOLD. Never recommend a move solely to fill a roster spot.

## Required gate outcomes

- ALLOW_FOR_REVIEW: every mandatory input is current, verified, complete, identity-matched, and internally consistent. This permits analysis, not automatic execution.
- BLOCKED: one or more mandatory inputs fail. Include machine-readable reason codes and human-readable explanations.
- HOLD: evidence is sufficient but the proposed move does not show a clear advantage over keeping the current roster.
- UNKNOWN: the provider did not supply a fact. Never convert UNKNOWN into false, zero, healthy, available, or unrostered.

## Required regression and acceptance tests

1. Wrong league ID blocks, even when the player/team names match.
2. Wrong team ID blocks, even when the league ID matches.
3. Wrong season blocks.
4. Incomplete all-team roster response blocks opponent/ownership conclusions.
5. Stale roster blocks add/drop advice.
6. Stale available-player list blocks a pickup recommendation.
7. Player listed as rostered cannot pass the available-player gate.
8. Global ownership percentage cannot establish league availability.
9. Unknown acquisition state cannot be rendered as free agent or waiver claim.
10. Waiver date is treated as a calendar date, not an invented exact clearance time.
11. A drop candidate absent from the current user's roster blocks the transaction.
12. A player on IR/inactive/bye cannot be recommended as a current starter without an explicit justified exception.
13. Conflicting player identity, team assignment, or injury evidence blocks.
14. A later-published or later-retrieved item cannot enter an earlier point-in-time decision snapshot.
15. Unknown scoring or roster settings block scoring-sensitive advice.
16. A different league's roster, standings, opponent, or waivers cannot satisfy any requirement.
17. A user correction forces a fresh provider read and is preserved in the audit trail.
18. The independent consistency pass catches a recommendation whose names do not match its evidence snapshot.
19. The final explanation displays the evidence timestamp, source class, key uncertainties, and decision rationale.
20. No blocked decision can be persisted as a successful recommendation or used to train the proof/calibration ledger as a valid forecast.

## Current implementation notes

The point-in-time evidence module and its tests already provide a useful base for timestamped, immutable, leakage-safe evidence snapshots. The existing decision gate also checks player-scoped evidence and conflicting claims. However, the Yahoo Flaim snapshot store deliberately labels imported snapshots `imported_unverified`; that is not equivalent to a directly verified, current roster or live waiver state. The recommendation-level gate described here must explicitly bind the full league/team/season identity and the live provider roster/availability snapshot before it can authorize advice.

## Completion standard

This specification is not proof of implementation. Mark a requirement complete only after:
- production code enforces it at the recommendation boundary;
- positive, negative, stale, conflict, cross-league, and missing-data tests pass;
- CI results are recorded against the exact commit;
- integration tests use provider-shaped fixtures and, where authorized, a real read-only Yahoo snapshot;
- outstanding limitations and external dependencies remain visible.

No merge or deployment is authorized by this document.
