# Phase 1 — Data Integrity Firewall

## Implemented foundation
- Strict evidence records with entity, category, provider ID, source, state and timezone-normalized UTC retrieval time.
- Category-specific freshness policy defaults; absent policy fails closed.
- Explicit availability and transaction state vocabularies.
- Provider-ID player crosswalk that refuses conflicting mappings and never matches on display name.
- Conflict ledger that records verified disagreements without silently choosing a winner.
- Payload SHA-256 provenance helper.
- Fail-closed decision gate for required evidence categories.
- Unit tests for freshness, unknown fields, identity collisions, conflicting claims and decision blocking.

## Important limitations
- The conflict ledger and crosswalk are currently in-memory primitives. They are not durable across restarts and are not yet safe for multi-process production use.
- No live provider ingestion, authoritative source registry, canonical NFL player master feed, or provider credential management exists yet.
- Availability and transaction enums define controlled vocabulary; they do not prove a player's real-world status.
- The default freshness windows are conservative engineering defaults, not validated optimal policies. Tune them with source SLAs and kickoff context before production.
- The decision gate currently evaluates evidence categories only. It does not yet validate league scoring, roster eligibility, game lock, or matchup model quality.

## Required next steps
1. Add durable database persistence and migrations for evidence, crosswalks and conflicts.
2. Add provider adapters and source trust policies with fixture-based contract tests.
3. Add league-scoped configuration and isolation constraints.
4. Expand the gate to validate game status, roster eligibility, league truth and model confidence.
5. Add audit events and operational monitoring.
