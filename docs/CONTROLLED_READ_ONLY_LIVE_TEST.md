# Controlled Read-Only Live Results Test

Last updated: 2026-12-18

## Purpose

This is the next live-data test that does not require Yahoo developer approval, Yahoo OAuth, or a paid NFL feed subscription. It exercises the authenticated D.N.A. staging API against the public nflverse weekly player-results CSV.

The endpoint is:

`GET /v1/results/weekly/preview?season=YYYY&week=N&season_type=REG`

The implementation is deliberately preview-only. A successful response must report:

- `status = preview_only`
- `source = nflverse:stats_player_week`
- `scoring_performed = false`
- `final_confirmation_required_to_score = true`
- `writes_performed = 0`

The endpoint scopes reconciliation to the authenticated JWT subject. It does not score prediction outcomes or mutate prediction/outcome rows. This tests real external feed retrieval and response parsing; it does **not** prove the requested week is final, prove final-score accuracy, or validate Yahoo league truth.

## Current verified baseline

Repository: https://github.com/ejbm2001/Fantasy-System

Branch: `integration/phase0-intelligence-reconciliation-2026-12-17`

Latest helper commit: `e9828d2b06298e5ace5124ecd22f15ba68a7f97a`.

Live-feed workflow introduced in `27426de048f489a12a927571758a742c7d77ba90`; secret masking and current-season check added in `a0faa8781ced4a23604c65cad2590d75f9cdf4bd`.

- [Push workflow 50287766584](https://github.com/ejbm2001/Fantasy-System/actions/runs/50287766584): all four jobs passed.
- [Pull-request workflow 50287773620](https://github.com/ejbm2001/Fantasy-System/actions/runs/50287773620): all four jobs passed.
- Python 3.11: 839 passed, 8 skipped, 5 warnings, 15 subtests passed.
- Python 3.12: 839 passed, 8 skipped, 5 warnings, 15 subtests passed.
- API smoke passed on both versions, including valid, missing, and tampered bearer-token checks.
- PostgreSQL immutability suite: 8 passed; migration and backup/restore verification passed.
- Dependency audit, Ruff lint, Ruff formatting, and SQLite migration checks passed.

These are CI results on disposable test infrastructure. They are not a live external-feed test.

**First live-feed run passed:** [workflow run 50288331074](https://github.com/ejbm2001/Fantasy-System/actions/runs/50288331074) completed successfully on 2026-12-18. The ephemeral API fetched and parsed the 2025 regular-season Week 18 nflverse release and returned **1,066 rows**. The disposable database had no canonical player crosswalks, so all 1,066 rows were correctly reported as unmapped; no identity was guessed. The response explicitly reported `scoring_performed=false` and `writes_performed=0`. This proves real external feed retrieval and CSV parsing through the authenticated API, not usable player mapping or result finality.

**Follow-up live-feed run also passed:** [workflow run 50288474674](https://github.com/ejbm2001/Fantasy-System/actions/runs/50288474674) completed successfully after masking the ephemeral CI signing secret. It retrieved **71 rows** for 2026 regular-season Week 15. Both the historical and current-season checks reported zero scoring and zero writes. All rows were unmapped because the isolated CI database intentionally contains no canonical player crosswalks; this is expected for a transport/schema smoke test and remains a separate readiness gate for usable player evidence. The CI secret is now masked in logs. The ordinary Python quality workflow and live-feed workflow are separate gates.

## Safety boundaries

1. Use a staging deployment and a disposable/staging database only. The helper script refuses non-staging hostnames, except localhost for local API testing.
2. Use a short-lived staging JWT for one authorized test user. Never paste a JWT into source code, commit it, or print it in logs.
3. This is a single HTTP GET. Do not invoke any scoring, outcome-write, Yahoo sync, lineup, waiver, or transaction mutation route.
4. The script fails unless the response explicitly confirms zero writes and no scoring.
5. Do not use this preview as evidence that a game/week is final. nflverse's current adapter does not establish authoritative finality or correction settlement.
6. Do not run this against production. Do not merge PR #9 or deploy without separate explicit approval.

## Run the guarded smoke test

The script is `scripts/live_results_preview_smoke.py`. It uses only the Python standard library.

Set these environment variables in a secure staging shell or secret manager; do not commit them:

- `DNA_LIVE_TEST_BASE_URL`: HTTPS staging API URL, e.g. `https://dna-staging.example.com`.
- `DNA_LIVE_TEST_JWT`: short-lived bearer token for a staging user.
- `DNA_LIVE_TEST_SEASON`: NFL season year.
- `DNA_LIVE_TEST_WEEK`: week number.
- Optional `DNA_LIVE_TEST_SEASON_TYPE`: `REG` (default) or `POST`.

Example after securely injecting the values:

```bash
python scripts/live_results_preview_smoke.py
```

Suggested sequence:

1. First test a completed historical release, such as season `2025`, week `18`, season type `REG`. This validates connectivity, CSV schema parsing, requested-week filtering, authentication and preview contract. It is not a prediction-accuracy test.
2. Then test the current season/week, if the feed release contains that week. Treat partial or zero-row results as a feed-availability observation, never as proof that players scored zero or games are final.
3. Preserve the script's sanitized JSON output with the test date, deployed commit SHA, staging environment identifier, and API response status. Do not preserve the JWT.

A pass means the staging API successfully fetched and parsed the public feed and returned a tenant-scoped preview while explicitly reporting zero scoring and zero writes. A failure should be classified as authentication, staging/API availability, upstream feed availability, feed schema, or read-only contract failure. Do not bypass a failed gate.

## Next live-test gates after this smoke

- SportsDataIO NFL live feed: requires an appropriate NFL subscription key and the separate operator key. Register the source disabled, enable only in staging, and perform one bounded sync after reviewing data rights and crosswalk coverage. This writes evidence into the staging database; it is not part of the read-only nflverse preview.
- Yahoo account/league truth: requires Yahoo app credentials and API entitlement for the Fantasy Sports scope. OAuth consent alone is not proof of entitlement. When available, connect one test Yahoo account and import a league read-only; do not connect or mix the user's two production leagues during this stage.
- Matchup win probability: still blocked from live claims until complete verified user/opponent lineups, a calibrated joint-outcome distribution, authoritative game status, and independently sourced final outcomes are connected end-to-end.
- Accuracy/calibration: keep synthetic and live-feed preview records out of accuracy metrics. Score only after finality and correction policy are independently established.

## Completion record

- [x] CI acceptance baseline green on push and PR workflows for commit `bdc67703e6be37313b3375f2b8012baa257961a4`.
- [x] Guarded staging-only read-only live-feed smoke script and ephemeral CI live-feed workflow committed.
- [x] Real external nflverse response captured and reviewed through the authenticated ephemeral API: 2025 REG Week 18 returned 1,066 rows; 2026 REG Week 15 returned 71 rows. All were unmapped in the empty disposable DB, with no guessed identities, zero scoring, and zero writes.
- [ ] Script executed against a separately deployed staging environment.
- [ ] SportsDataIO entitlement/live NFL ingestion verified (separate gate).
- [ ] Yahoo API entitlement/OAuth/league truth verified (separate gate).
- [ ] No production readiness or predictive accuracy claim until all relevant gates pass.
