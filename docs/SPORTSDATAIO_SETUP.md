# SportsDataIO NFL Integration — Secure Setup and Acceptance

## Current status

The repository contains a tested, provider-neutral HTTPS JSON adapter and a SportsDataIO adapter scaffold. It does **not** have a live SportsDataIO connection. Do not treat endpoint builders or mocked tests as proof of live data access.

## 1. Confirm the commercial account and rights

Before enabling the feed, confirm in writing that the selected SportsDataIO NFL subscription permits:
- The required NFL endpoints (injuries, depth charts, transactions; later usage, odds, props, and weather as licensed).
- Automated polling at the intended cadence and the account's rate limits.
- Storage/retention of normalized and raw data, if raw payloads are retained.
- The intended display and redistribution of derived insights to D.N.A. subscribers.

Do not assume a trial or an API key includes NFL access or redistribution rights.

## 2. Store the credential outside source control

For GitHub Actions, add a repository or environment secret named:

`SPORTSDATAIO_API_KEY`

Use GitHub's Settings → Secrets and variables → Actions → New repository secret (or a protected environment secret). Enter the key in GitHub's secret form only. Never paste it into chat, commit it, put it in a URL, or add it to a checked-in `.env` file.

For local development, inject the same variable from an approved secret manager. Do not print it in logs. Rotate it immediately if it is exposed.

## 3. Validate each feed contract before enabling polling

For each endpoint and season/week/date combination:
1. Obtain an authorized sample response and the matching data dictionary.
2. Configure explicit JSON paths for record ID, player, team, event/update timestamp, statement, and optional source URL.
3. Confirm timestamps include timezone offsets and that identifiers are stable across repeated polls.
4. Add fixture-based contract tests using a sanitized sample response.
5. Verify source attribution, freshness handling, duplicate suppression, and cross-source conflict reporting.
6. Confirm the adapter's request headers and rate-limit behavior without logging credentials.

The current factory intentionally requires field paths as inputs; no vendor field mapping is guessed.

## 4. Production acceptance gates

Do not enable scheduled ingestion until all gates pass:
- A live, authorized request succeeds for each required feed.
- Response schemas are validated against current vendor documentation and sanitized fixtures.
- Empty results, partial outages, 401/403, 429, 5xx, malformed JSON, and schema drift have explicit tests/monitoring.
- Retries use bounded backoff and respect provider rate limits; outages are visible and never represented as an empty successful scan.
- Every normalized claim preserves provider, record ID, event time, retrieval time, and source URL where available.
- A second official report corroborates high-impact injury/transaction claims where possible; disagreement is surfaced, not silently resolved.
- Retention, redistribution, privacy, and deletion obligations are documented.

## 5. Next implementation sequence

1. Confirm account entitlement and data-use rights.
2. Configure `SPORTSDATAIO_API_KEY` in the secret manager.
3. Validate injuries, depth-chart, and transaction payload contracts separately.
4. Add sanitized contract fixtures and integration tests.
5. Implement bounded retries, rate-limit handling, health checks, and scheduled polling.
6. Add official-source corroboration and operational conflict alerts.

A configured secret alone does not establish that the live integration is working. Report live status only after successful authorized requests and passing contract tests.
