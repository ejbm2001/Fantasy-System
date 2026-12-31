# Database-backed source governance

## What changed

The production persistence layer now has a separate `source_governance` record
for each provider source. It records an explicit trust tier, licensing status,
timestamp semantics, entity-type and category freshness coverage, policy
version, reviewer, review reference, review timestamp and active state.
Operators provision or revise policies through the authenticated
`PUT /v1/operations/sources/{source_key}/governance` endpoint. Every revision
must use a new policy version and creates an immutable `source_governance_events`
audit record protected against update/delete by SQLite and PostgreSQL triggers.
Evidence records also have a distinct nullable `observed_at` timestamp; it is
never inferred from `retrieved_at`.

## Enforcement

The persisted player/team evidence gates and verified projection loader call
`evaluate_source_eligibility`. Evidence is eligible only when:
- the source exists, is enabled and declares the category;
- an active operator-reviewed governance record exists;
- trust tier is primary-authorized or secondary-corroboration;
- license status is confirmed;
- timestamps represent source-observed or published time;
- entity type is covered;
- observed, retrieved and decision timestamps are chronologically valid;
- an explicit per-category positive freshness limit exists and is met;
- policy review provenance is complete and not future-dated.

Missing governance, observation time or freshness policy fails closed. Existing
legacy evidence rows have no `observed_at` value and existing sources have no
governance record after migration. They therefore cannot satisfy governed
forecast evidence until source owners are reviewed and ingestion adapters store
real source-observation/publication timestamps.

## SportsDataIO timestamp mapping

The NFL data dictionary documents record-level `Updated` timestamps for
injury records, depth-chart records, transaction records, and player-game
projection records. The adapter maps those per-record values to
`evidence_records.observed_at`, interpreting naive timestamps as US Eastern
Time as specified by the provider and normalizing them to UTC. The transaction
`Date` field is the time the transaction took place, not the record's update
time; the projection `GameDate` field is scheduled kickoff, not the projection
update time. Neither is substituted for `Updated`.

The PlayerDetail feed's current injury status has no documented record-level
`Updated` field in the NFL data dictionary. The adapter therefore no longer
persists PlayerDetail injury statuses or infers `not_reported` from that
snapshot. Player profile identity/team claims likewise remain without
observation timestamps and cannot pass governed forecast evidence. If a
documented `Updated` value is absent, the adapter stores a null observation
timestamp; malformed values fail the feed batch. Governance continues to block
all records without a real observation timestamp.

Provider documentation references:
- NFL data dictionary: https://sportsdata.io/developers/data-dictionary/nfl
- NFL API documentation: https://sportsdata.io/developers/api-documentation/nfl
- NFL workflow guide: https://sportsdata.io/developers/workflow-guide/nfl

## Important limitation

This migration does not approve any commercial provider, grant license rights,
authenticate source payloads, or prove a source is factually correct. A human
operator must validate contract/license terms, data dictionary, timestamp
semantics and coverage before activating a policy and must retain the supporting
review reference. No production source is auto-approved. Existing feeds may
continue to be collected for research and auditing, but legacy records cannot
be used as verified governed forecast evidence until migrated with trustworthy
source timestamps.
