# D.N.A. Yahoo Waiver Ranking API

**Route:** `POST /v1/dna/leagues/yahoo/{league_id}/waivers/rankings`

## Authentication and provider requirements

- Requires a valid D.N.A. bearer token.
- Resolves the D.N.A. owner from the signed token; owner IDs in candidate payloads are never trusted.
- Requires exactly one connected Yahoo account and a verified, fresh Yahoo league/team profile imported through authenticated OAuth.
- Refreshes an expired Yahoo token server-side.
- Fetches the complete available-player pool directly from Yahoo, follows pagination to a terminal page, and resolves every provider player ID through the canonical identity crosswalk.
- A partial page walk, duplicate/ambiguous player identity, empty pool, stale league profile, or Yahoo API denial blocks ranking.

## Candidate evidence contract

Each candidate contains a complete add/drop scenario comparison and pregame game-state evidence. Every evidence `source_record_id` must be the primary key of an existing `SourceClaimRow`. The claim must:

- belong to the expected player and evidence category;
- have `evidence_class=verified_fact`;
- reference an enabled `SourceRegistryRow`;
- use a category allowed by that registry entry; and
- have a capture timestamp matching the supplied evidence timestamp and satisfy category freshness.

The game-state claim must use `claim_type=game_status`, be for the added player, and have `metadata_json.game_state` matching the submitted state. Its source registry must explicitly support `game_state`.

Candidate scope must exactly match the authenticated owner, Yahoo provider, path league ID, requested season/week, and current persisted league configuration hash. The ranking service independently enforces complete pool membership, roster drop membership, position, bye and game-state restrictions, and add/drop evidence gates.

## Request fields

- `season`, `week`: exact fantasy season and decision week.
- `candidates`: 1–300 serialized `WaiverRankingCandidate` objects. Each contains `decision`, `game_state`, `game_state_source`, `game_state_record_id`, `game_state_retrieved_at`, and `game_state_verification`.
- `top_n`: 1–25 per position; defaults to five.
- `positions`: selected position groups; defaults to QB/RB/WR/TE/K/DEF.

## Output and safety

- Ranking is separated by position.
- Temporary moves rank on short-term expected point delta; permanent moves rank on full-horizon expected point delta.
- The result carries source provenance, exclusions, and the explicit `scenario_probability_calibrated=false` status.
- The API is read-only. It does not submit waiver claims, change a lineup, or mutate Yahoo.
- Scenario probabilities and player projections are upstream inputs. The endpoint does not independently validate their predictive calibration or claim win-probability accuracy.

## Live verification boundary

Offline tests and CI validate code paths only. Real Yahoo provider verification still requires an approved Yahoo application, an authorized connected account, a complete live import, and a successful authenticated API request. Until then, no live-provider or production-readiness claim is made.
