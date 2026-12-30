# NFL evidence ingestion boundary

## Purpose

The provider-neutral ingestion service accepts structured NFL player transaction and injury/availability claims. It is a normalization and persistence boundary, not a live provider client and not a guarantee that a claim is true.

## Required controls

- A source must exist in `source_registry`, be explicitly enabled, and list the requested evidence category.
- The player must already resolve to a canonical ID in `nfl_players`; display names are never used as identity keys.
- Only injury and transaction categories are currently accepted.
- Injury values are normalized against the supported availability enum; transaction values are normalized against the explicit transaction-state enum.
- Injury claims older than four hours and transaction claims older than six hours are rejected from the current stream. Future timestamps are rejected.
- Each persisted record retains provider key, provider record ID, retrieval time, state, source URL and optional payload digest.
- Replayed provider record IDs are idempotent when the normalized claim and provenance match; reuse of an ID with changed content is rejected for manual review. A database unique index on provider, provider record ID, entity type, entity ID and category enforces this across concurrent workers; insert races are handled through a savepoint and winner re-check. The migration aborts if existing duplicate keys are found and requires explicit operator reconciliation.
- Conflicting current verified claims from different providers are persisted in the conflict ledger. The service never chooses a winner.
- Claims default to inferred unless the adapter explicitly supplies a verified state. Enabling a source is an operator governance decision, not proof of its authority.

## Deliberate limitations

No provider API is connected. There is no automatic source discovery, provider signature verification, retry/backoff, raw payload vault, transaction-event semantic reconciliation, injury practice participation model, inactive feed, depth chart ingestion, or live NFL player bootstrap. Do not enable a production source until its licensing, identity guarantees, field authority, update cadence and failure behavior have been reviewed.

## Tests

The unit tests cover disabled-source rejection, category authorization, canonical player requirements, status normalization, stale/future rejection, provenance persistence, exact replay idempotency, changed-payload record-ID reuse rejection and cross-provider conflict persistence. Passing unit tests do not establish that any real source is accurate or connected.
