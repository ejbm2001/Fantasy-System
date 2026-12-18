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

## D.N.A. snapshot persistence API

The normalized bundle can now be stored through the authenticated D.N.A. API:

- `POST /v1/yahoo/leagues/{league_id}/flaim-snapshots` with a JSON body
  `{"snapshot": <normalized bundle>}`.
- `GET /v1/yahoo/leagues/{league_id}/flaim-snapshots/latest?season=2026` returns
  the latest snapshot for the authenticated D.N.A. owner only.

The upload endpoint derives `owner_id` exclusively from the validated bearer JWT;
it does not accept a caller-supplied owner. It rechecks the exact league/team
allowlist, source labels, `imported_unverified` state, 2026 season, timezone-aware
timestamp, all 12 team rosters, cross-team player uniqueness, owned-roster agreement,
and roster-versus-available-player consistency. It stores the complete JSON snapshot
with a SHA-256 digest in an append-only table. SQLite and PostgreSQL migrations install
update/delete rejection triggers. The read endpoint is tenant-scoped and returns
only the latest snapshot for the requested league and season.

**Important limitation:** the API validates the declared Flaim source labels and
snapshot structure; it cannot cryptographically prove that an uploaded JSON document
originated from Flaim. These records remain `imported_unverified` and cannot satisfy
authenticated Yahoo OAuth, verified roster eligibility, lineup, waiver, or trade
safety gates. The Flaim reads and D.N.A. upload are separate steps; no automatic
connector-to-local-server transport is claimed.

For a local D.N.A. API, save the normalized adapter output as a JSON file and run
the upload helper from the repository root:

```bash
export DNA_API_BASE_URL="http://127.0.0.1:8000"
export DNA_BEARER_TOKEN="<your D.N.A. bearer token>"
python scripts/upload_flaim_yahoo_snapshot.py \
  --league-id 131831 --snapshot ./return-of-the-masters.json

python scripts/upload_flaim_yahoo_snapshot.py \
  --league-id 1308208 --snapshot ./house-of-pain.json
```

The helper reads the bearer token only from the environment, checks the file's
league ID against the selected allowlisted route, and sends a single POST request.
It never logs or prints the token and never calls Yahoo. Keep the JSON files private;
they contain roster and league information.

No real snapshot has yet been uploaded to a running D.N.A. backend. No merge or
deployment is authorized.
