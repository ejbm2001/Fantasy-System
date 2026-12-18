# Source Claim Ledger — Phase 1 Engineering Notes

## Implemented
- Canonical NFL team registry model and idempotent seed operation for all 32 franchises.
- Immutable claim ledger with publisher, URL, author, subject, claim type, evidence class, publication/capture/effective timestamps, forecast probability, independence cluster, correction pointer, and metadata.
- Claim fingerprint idempotency; retries return the stored claim and conflicting metadata is rejected.
- Append-only claim relations for corroboration, contradiction, correction, republication, and updates.
- Point-in-time reads require both publication and capture timestamps to precede the cutoff, preventing late-captured information from leaking into historical forecasts.
- SQLite and PostgreSQL triggers protect claims and claim relations from updates/deletes.

## Boundaries
- Existing source registry is reused; registering a source does not enable collection.
- No website scraping, polling, social ingestion, NLP classification, automatic entity resolution, or source scoring is implemented here.
- Independence clusters must be assigned by a future collector; distinct publishers are not automatically independent.
- Team registry is identity only, not a depth chart or dominance ranking.
- Provider licensing, terms, rate limits, and retention must be reviewed before enabling collectors.
- Public football evidence remains separate from private tenant league/roster data.

## Verification
Unit tests cover 32-team seeding, claim provenance, idempotency/collision handling, evidence-class validation, timestamp validation, point-in-time filtering, relation integrity, and SQLite immutability. Migration tests and PostgreSQL immutability acceptance tests must also be extended and run before production use.
