# D.N.A. Provider Integration & Source Reliability Layer

## Purpose
A provider-neutral evidence boundary between external football feeds and D.N.A.'s event/decision engines. It preserves provenance, freshness, independence, conflicts and explicit source reliability inputs.

## Current contract
- `ProviderProfile`: stable provider ID, display name, configured reliability in [0,1], independence group and enabled state.
- `ProviderObservation`: unique observation ID, canonical fact key, subject ID, normalized value, provider ID, source URL, evidence status, source-observed timestamp, received timestamp and optional confidence.
- `build_provider_reliability_report`: validates profiles and observations, excludes stale/future observations, rejects duplicate IDs and unknown/disabled providers, groups evidence by fact and subject, and reports independent corroboration or conflicting verified values.

## Safety rules
1. Multiple brands or endpoints in one configured independence group count as one independent source.
2. Only verified observations count toward corroboration.
3. Conflicting verified values block downstream readiness; reliability weights do not select a winner.
4. Stale/future data is excluded rather than refreshed by receipt time.
5. Reliability weights are explicit configuration, not learned truth. Calibration must use a verified historical outcome ledger and backtesting.
6. Provider adapters must authenticate, schema-validate, normalize and identity-map payloads before observations enter this module.
7. Keep player/team/season/game/provider and fantasy-league identities partitioned. Never blend league-specific roster/scoring truth across leagues.
8. This layer does not fetch APIs, store credentials, poll feeds, persist queues or produce fantasy points/win probabilities.

## Integration sequence
1. Select licensed/authorized provider contracts and document rate limits, permitted use, attribution and retention.
2. Implement isolated adapters that emit `ProviderObservation` objects.
3. Add durable ingestion, retry/backoff, idempotency storage, dead-letter review and observability.
4. Calibrate source reliability against verified historical outcomes; version weights and retain prior versions.
5. Connect approved reports to the live event intake and decision safety gate.
6. Run shadow comparisons before allowing provider evidence to affect recommendations.

## Acceptance tests
The unit suite covers independent corroboration, shared ownership independence groups, conflicting verified values, projected evidence, stale/future observations, unknown/disabled providers, duplicate IDs, confidence bounds and timezone validation.


## Decision gate
When provider observations are supplied to `Recommendation`, the main decision report embeds the source reliability report. Conflicts, stale/future data, uncorroborated facts, and rejected provider observations add explicit missing-evidence reasons and prevent a ready-for-human-review status.
