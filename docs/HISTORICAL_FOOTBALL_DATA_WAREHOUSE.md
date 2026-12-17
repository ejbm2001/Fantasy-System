# D.N.A. Historical Football Data Warehouse

## Current implementation
`dna/warehouse.py` provides an append-only SQLite persistence adapter for:
- Source snapshots with provider ID, source event ID, retrieval timestamp, canonical JSON and SHA-256 digest.
- Historical facts with entity, metric, value, unit, event timestamp, retrieval timestamp, season/week and source snapshot.
- Immutable forecast and outcome persistence, with round-trip loading for the calibration engine.
- Query filters for entity, metric and league.
- SQLite integrity checks.

## Data isolation
NFL player/game facts can be shared across leagues when they represent the same real-world event. Fantasy-point facts are league-specific and require both `league_id` and `scoring_config_id`. Never compare or aggregate fantasy points across leagues unless scoring configuration equivalence is explicitly verified. Keep team and league identifiers scoped to their provider/account identity in the ingestion adapter.

## Provenance and integrity
Every fact references an immutable source snapshot. Snapshot content is canonicalized and hashed. Duplicate provider/source-event identities are rejected to make retries idempotent. Facts, snapshots, forecasts and outcomes have database triggers preventing updates and deletes; corrections must be appended as new records with new IDs and explicit correction linkage in a future schema extension.

## Feed adapter boundary
This repository does not yet authenticate to NFL data vendors, Yahoo, ESPN, Sleeper, weather providers or odds feeds. Adapters must:
1. Authenticate through authorized credentials and respect provider terms/rate limits.
2. Record provider identity and actual retrieval time.
3. Preserve original payloads and source event IDs.
4. Normalize facts without losing source fields.
5. Reject ambiguous player/team IDs and conflicting observations for review.
6. Keep injury, participation, transactions, depth charts, snap/route/target/carry and game/weather/market facts distinct and timestamped.
7. Never manufacture missing values or retroactively backdate retrieval times.

## Football event records\nSchema version 2 adds immutable injury, practice, transaction, depth-chart, team-assignment, suspension, return-to-play and coaching event records, each linked to a source snapshot. The migration upgrades version 1 databases in place without rewriting existing facts.\n\n## Limitations / next phase
The adapter is local SQLite, not a hosted multi-user database. No live source connector, persistent scheduled poller, raw NFL statistics feed, player identity crosswalk, schema migration beyond version 1, backup/restore automation, or operational monitoring is included. A production deployment requires encrypted managed storage, tenant isolation, access controls, retention policy, backups, migration testing and provider-specific compliance review.
