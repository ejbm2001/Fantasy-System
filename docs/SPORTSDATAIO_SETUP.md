# SportsDataIO NFL Integration — Secure Setup and Acceptance

## Current status

The repository contains a provider-neutral HTTPS JSON adapter, a SportsDataIO adapter scaffold, and a fail-closed feed-contract validator. It does **not** have a live SportsDataIO connection or verified NFL response mappings. The checked-in contract at `config/sportsdataio_nfl_feeds.json` is intentionally disabled and contains no guessed endpoint or field mappings.

## 1. Confirm the commercial account and rights

Before enabling the feed, confirm in writing that the selected SportsDataIO NFL subscription permits:
- The required NFL endpoints (injuries, depth charts, transactions; later usage, odds, props, and weather as licensed).
- Automated polling at the intended cadence and the account's rate limits.
- Storage/retention of normalized and raw data, if raw payloads are retained.
- The intended display and redistribution of derived insights to D.N.A. subscribers.

Do not assume a trial or an API key includes NFL access or redistribution rights.

## 2. Store the credential outside source control

For GitHub Actions, add a repository or environment secret named `SPORTSDATAIO_API_KEY` in GitHub Settings → Secrets and variables → Actions. Enter the key in GitHub's secret form only. Never paste it into chat, commit it, put it in a URL, or add it to a checked-in `.env` file. For local development, inject it from an approved secret manager. Do not print it in logs.

## 3. Complete the feed contract

The JSON contract requires:
- `contract_version: 1` and `provider: sportsdataio`.
- Explicit true attestations for `licensed_access_confirmed` and `schema_reviewed`.
- Exactly one mapping each for injuries, depth charts, and transactions.
- Exact endpoint URLs on `https://api.sportsdata.io/v3/nfl/` (no userinfo, query string, fragment, alternate port, or other host).
- Explicit JSON paths for record array, stable record ID, player, team, event timestamp, statement, and optional source URL.

Obtain authorized sample responses and the matching data dictionary before filling mappings. Validate timezone offsets, stable identifiers, status semantics, source attribution, and feed-specific meanings. Add sanitized response fixtures to tests. The validator rejects missing mappings, unknown mapping keys, arbitrary hosts, URL credentials, and incomplete feed sets. It does not certify that a vendor contract is commercially authorized; the two review attestations must only be set after that review actually occurs.

## 4. Production acceptance gates

Do not enable scheduled ingestion until all gates pass:
- A live, authorized request succeeds for each required feed.
- Response schemas are validated against current vendor documentation and sanitized fixtures.
- Empty results, partial outages, 401/403, 429, 5xx, malformed JSON, and schema drift have explicit tests/monitoring.
- Retries are bounded and respect provider rate limits; outages are never represented as empty successful scans.
- Every normalized claim preserves provider, record ID, event time, retrieval time, and source URL where available.
- High-impact injury/transaction claims are corroborated by an official report where possible; disagreement is surfaced.
- Retention, redistribution, privacy, and deletion obligations are documented.
- A separately reviewed live polling runner, durable production storage, alert delivery, and rollback plan are accepted.

The scheduled workflow currently validates configuration only. Even a valid contract and configured secret do not initiate live polling.

## 5. Remaining sequence

1. Confirm NFL subscription entitlement and data-use rights.
2. Obtain current data dictionary and authorized sanitized examples for all three feeds.
3. Fill the disabled JSON contract with exact reviewed URLs and field paths.
4. Add fixture tests and run live authorized acceptance checks in a protected environment.
5. Complete and review the live polling runner, persistent production storage, monitoring, and authorized notification integration.
6. Enable scheduled polling only after explicit operational acceptance.


## 6. Polling runner and durable state

The repository now includes `dna/polling.py` and `scripts/run_nfl_refresh.py`.
The runner polls each configured feed independently, keeps successful feed
results when another feed fails, records sanitized per-source health, persists
alerts, and advances a source cursor only after a successful fetch. A bounded
overlap is applied to stored cursors to reduce boundary gaps. Empty successful
feeds are distinct from failed requests.

The executable entrypoint requires all of the following before making a
network request:
- `SPORTSDATAIO_API_KEY` supplied through the runtime secret manager.
- `SPORTSDATAIO_NFL_FEEDS_ENABLED=true`.
- `SPORTSDATAIO_NFL_FEEDS_CONFIGURED=true`, set only after licensed schema review.
- `SPORTSDATAIO_LIVE_POLL_ACCEPTED=true`, an independent explicit operations gate.
- `DNA_NFL_REFRESH_DB` pointing to a durable writable SQLite database location.

The GitHub scheduled workflow remains a configuration-only gate. It does not
invoke the live runner because hosted GitHub runner disks are ephemeral and
would not preserve cursor, health, or alert state between scheduled jobs.
Run the live entrypoint only in an approved protected environment with durable
storage, after the vendor contract and sanitized fixture tests have been
reviewed. Do not enable live polling merely because unit tests pass.
