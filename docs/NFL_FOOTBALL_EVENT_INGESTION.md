# NFL Injury, Transaction, Depth-Chart and Coaching Event Ingestion

## Implemented
`dna/football_events.py` defines normalized event records, an authorized-provider adapter contract, validation and append-only warehouse ingestion. Supported event categories:
- Injury status and practice participation.
- Roster transactions and team assignment.
- Depth-chart changes.
- Coaching changes.
- Suspension status and return-to-play status.

Events retain provider/source IDs and URLs, entity/team IDs, status, event timestamp, retrieval timestamp, season/week, details and optional correction linkage. The warehouse stores immutable event records linked to immutable source snapshots. The schema upgrades from version 1 to version 2.

## Intelligence safeguards
- Provider identity must match the adapter.
- Injury/practice statuses are controlled vocabularies; unknown status values are rejected for review.
- Retrieval timestamps cannot be later than the requested `as_of` cutoff or earlier than the event timestamp.
- Duplicate source-event retries are idempotent. Changed payloads under the same source event ID are rejected.
- Corrections require a new source event ID and an explicit link to an existing event; original records remain unchanged.
- Events can be queried by player, team, category and retrieval cutoff to reconstruct what D.N.A. knew at a historical decision time.
- A reported injury status is not a medical diagnosis or proof of future availability. D.N.A. must preserve source and uncertainty and not infer a return date.

## Provider boundary
No real provider API, injury wire, roster feed, depth-chart feed or coaching news feed is connected by this module. A provider-specific adapter must authenticate, honor licensing and rate limits, map canonical player/team identities and return timestamped records. No live or autonomous monitoring claim is warranted until real responses are tested.
