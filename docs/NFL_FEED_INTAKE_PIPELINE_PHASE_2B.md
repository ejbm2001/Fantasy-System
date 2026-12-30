# NFL Feed Intake Pipeline — Phase 2B

## Implemented

- Parses caller-supplied RSS 2.0 and Atom 1.0 XML into normalized feed items.
- Preserves registered source key, publisher, feed URL, original item ID, article URL, author, publication time, capture time, title, summary, and stable fingerprint.
- Rejects malformed XML, DTD/entity declarations, oversized payloads, unsupported feed types, invalid URLs, and invalid capture timestamps.
- Bounds feed size and entry count. Entries with missing/invalid publication timestamps or invalid links are reported as skipped; capture time is never substituted for publication time.
- Deduplicates exact same-source feed entries within a poll and checks the persisted source-claim ledger across later polls. Repeated intake returns the original claim instead of creating a second claim. Different publishers are never merged merely because content may be syndicated.
- Flags correction, retraction, clarification, and update wording for review. A correction target is never guessed; a reviewer must explicitly link the target claim.
- Converts reviewed feed items into the append-only source-claim ledger only when the source is registered, enabled, and approved for the category.
- Records feed provenance in claim metadata. Explicit correction and republication links are retained as claim relations.

## Boundaries

- This is a parser and intake pipeline, not an autonomous crawler. It makes no network requests, polls no feeds, scrapes no articles, and enables no source.
- The caller must obtain feed bytes lawfully and provide the actual capture timestamp.
- Feed summaries are metadata, not independently verified facts.
- Team/player identity, claim category, and evidence class remain explicit reviewed inputs.
- Correction wording is a review signal, not proof a prior claim is false.
- Cross-publisher provenance is retained; independence/corroboration analysis remains separate.
- Existing claims and forecast outcomes are never modified.

## Verification

Tests cover RSS/Atom parsing, attribution and timestamps, unsafe XML, missing/future timestamps, in-batch and persisted duplicate handling, preservation of separate publisher provenance, source approval, and explicit correction linking. Full CI is the release gate.


### Controlled HTTPS feed retrieval

- The source registry has an explicit per-publisher feed URL allowlist, empty by default.
- `fetch_approved_feed` requires an enabled source and exact URL match, HTTPS, a public DNS destination, no URL credentials/fragments, no redirects, bounded response bytes, bounded timeout, and an XML feed content type when supplied.
- Feed bodies are streamed and size-checked before parsing. Compression is rejected. Capture time is assigned at retrieval (or supplied by a controlled caller) and remains distinct from publication time.
- This is a controlled retrieval primitive, not a scheduler or autonomous crawler. Production deployment must additionally enforce outbound network egress restrictions to prevent DNS-rebinding/TOCTOU attacks at the infrastructure layer.

- Each retrieval attempt that reaches network validation writes an append-only audit event with outcome, HTTP status when available, payload SHA-256, item/skipped counts, timestamps, and a bounded error code. The caller owns the surrounding database transaction and must commit the session to persist the audit row, including after catching a retrieval exception.
