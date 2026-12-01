# Phase 1 — Data Integrity Firewall

## Purpose
Prevent inaccurate, stale, ambiguous or conflicting data from entering D.N.A. decision calculations as trusted facts.

## Required evidence envelope
Every provider-derived fact should carry provider/source name, provider stable entity ID, canonical entity ID after resolution, UTC retrieval time, verified/inferred/unknown status, category-specific freshness evaluation, and an auditable source reference or payload hash where permitted.

## Identity rules
- Resolve players by provider IDs and crosswalks, not display name alone.
- Treat names as descriptive fields, not unique identifiers.
- Do not automatically merge ambiguous identities.
- Keep NFL team assignment separate from fantasy roster ownership.
- Preserve source disagreements for review rather than silently overwriting them.

## Availability and transaction rules
- Distinguish confirmed inactive/out, doubtful, questionable, probable, limited practice, full practice and unknown.
- Distinguish completed transactions from reports or rumors.
- Track source and retrieval time for injury, transaction and depth-chart evidence.
- Revalidate critical availability close to lineup lock.
- A missing update is not evidence that a player is healthy.

## Freshness
Freshness windows must be configured by data category and decision context. The 24-hour helper default in the starter is a technical example only, not an approved universal policy for injuries, inactives, transactions, weather or projections.

## Decision gate
Block or explicitly downgrade downstream recommendations when critical identity, team, availability, league scoring or roster facts are unknown, stale or conflicting.

## Initial implementation status
Implemented in starter: typed player identity evidence envelope; explicit evidence status; timezone-aware retrieval timestamps; deterministic freshness helper with caller-selected age window; tests authored.

Not implemented: provider ingestion; canonical player crosswalk and duplicate resolution; conflict ledger; category-specific freshness configuration; injury and transaction state machines; league truth integration; decision blocking and audit trail.
