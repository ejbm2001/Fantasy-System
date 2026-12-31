# D.N.A. Source Intelligence Registry

## Purpose
The registry is a fail-closed policy layer between provider adapters and the
point-in-time feature gate. Source identity, licensing, timestamp semantics,
declared coverage and feature freshness must be explicit.

## No implied provider endorsement
The code ships with **no pre-approved real-world provider profiles**. A source
must be registered only after verifying its authorization, license, data
dictionary, entity mapping, coverage, correction behavior and timestamp
semantics. A provider name or reputation alone does not establish a license,
reliability score or field-level authority.

## Required profile attributes
- Exact source identifier matching adapter evidence.
- Trust tier: primary authorized, secondary corroboration, community
  unverified, or unknown. Only the first two are eligible.
- License state: confirmed, unknown or restricted. Only confirmed is eligible.
- Timestamp semantics: source-observed, published, retrieval-only or unknown.
  Retrieval-only and unknown timestamps cannot support point-in-time forecasts.
- Explicit feature and entity-type coverage.
- Per-feature maximum age in seconds.
- Optional known feed lag, coverage notes, correction policy and documentation.

Known feed lag is metadata only. It is not automatically subtracted from source
timestamps or treated as verified latency. Configure it only when supported by
provider documentation or measured operational evidence.

## Enforcement contract
SourceRegistry.validate runs before feature transformation. It rejects
unregistered sources, unauthorized tiers, unconfirmed licenses, non-point-in-
time timestamp semantics, unsupported feature/entity coverage and stale
source-specific observations. Eligible evidence then passes the existing core
cutoff, ingestion-time, league/scoring/season/week, duplicate and conflict gate.

All policy rejections are retained as reason-coded audit entries. Missing
required features remain explicitly unknown and prevent eligibility. The
registry does not authenticate providers, establish player identity, prove
license rights, or guarantee source truth.

## Operational requirements before live use
1. Review and approve each source profile against a current contract and data
   dictionary; retain approval evidence and review date.
2. Authenticate provider requests and preserve payload hashes, source-record
   IDs, observation/publication timestamps and retrieval times.
3. Maintain entity crosswalks and quarantine ambiguous player/team mappings.
4. Monitor observed lag, missingness, schema drift, correction rates and
   provider outages. Disable sources when policy checks fail.
5. Keep league and scoring scope attached through feature generation/inference.
6. Record registry version and rejection reasons with every forecast.

## Current limitations
This is a tested policy primitive, not a live source connection. No actual
provider has been approved or added to the default registry. No live model
inference adapter currently invokes it as a mandatory production gate. It does
not provide source authentication, signatures, legal license review, automatic
trust scoring, database persistence or source-health monitoring.
