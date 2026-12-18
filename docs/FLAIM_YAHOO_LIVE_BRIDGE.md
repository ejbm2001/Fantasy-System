# Flaim-to-D.N.A. Yahoo live snapshot bridge

## Purpose

This bridge lets D.N.A. test against live, read-only Yahoo league data retrieved
through the user's authorized Flaim connection while Yahoo developer approval is
pending. It is deliberately separate from D.N.A.'s Yahoo OAuth integration.

## Fixed targets

- Return of the Masters: Yahoo league `470.l.131831`, owned team ID `8` (BRUNO BOYS).
- House of Pain: Yahoo league `470.l.1308208`, owned team ID `2` (Orange Crush).

The adapter allowlists only these two league/team pairs. Every source result must
identify the same league. All-team roster retrieval must be complete, contain the
configured 12 teams, and include the configured owned team. The separately fetched
owned roster must agree with that team's all-team roster.

## Required Flaim reads per league

1. `get_league_info` for settings and scoring.
2. `get_roster(all_teams=true)` for all 12 teams and complete rosters.
3. `get_roster(team_id=8 or 2)` for the user's own roster.
4. `get_free_agents(count=100)` for available players and provider acquisition state.
5. `get_standings` for league context.

All reads are timestamped together. A subsequent refresh should create a new
snapshot; do not treat these independently fetched results as a transactionally
atomic Yahoo snapshot.

## Trust and safety boundary

- Output is `imported_unverified`, never `verified`.
- Source is identified as `flaim_connected_yahoo`, not authenticated D.N.A. Yahoo OAuth.
- The adapter does not create Yahoo OAuth tokens, canonical player crosswalks, or
  verified lineup eligibility.
- Never use this bridge to authorize lineup edits, waiver claims, drops, or trades.
- Reject league-ID mismatches, incomplete rosters, missing/duplicate team identities,
  duplicate player identities, roster/availability contradictions, and timezone-free
  retrieval timestamps.
- Available-player lists are best-effort live reads, not a frozen full inventory.
  Injury and acquisition state may change after retrieval.

## Current implementation boundary

The pure normalization and validation adapter plus unit tests are implemented in
`dna/yahoo_live_snapshot_bridge.py`. Persistent storage and an authenticated D.N.A.
API upload route remain separate follow-up work. No merge or deployment is authorized.
