# D.N.A. Development Completion Ledger

**Branch:** `main` (PR #43 merged 2026-12-30; merge commit `45c668ca44444405a334feabf804780a5147dbd6`)
**Baseline:** Consolidated D.N.A. integration is merged into `main`; production release remains gated.

| Workstream | State | Evidence / next gate |
|---|---|---|
| Anticipatory intelligence requirements | Documented | [Architecture specification](./ANTICIPATORY_INTELLIGENCE_SPEC.md) |
| Canonical evidence and event models | Implemented; CI-verified | `dna/models.py` |
| Direct event-to-beneficiary detection | Implemented; CI-verified | `dna/opportunities.py` |
| Multi-hop injury/role impact graph | Implemented; CI-verified | `dna/impact_graph.py` |
| Provider-neutral NFL ingestion contract | Implemented; CI-verified | `dna/data_ingestion.py`; freshness, provenance, deduplication, conflict tests |
| Configurable HTTPS JSON feed adapter | Implemented; CI-verified | `dna/http_adapter.py`; runtime secrets, injectable transport, strict field/timestamp validation |
| Provider reliability primitives | Implemented; CI-verified | `dna/reliability.py`; retries, Retry-After, source health and SQLite persistence |
| Scheduled-refresh orchestration | Implemented; CI-verified | `dna/monitoring.py`; partial success, health, deterministic alerts |
| Durable alert history | Implemented; CI-verified | `dna/alert_store.py`; stable IDs, first/last seen, occurrence count |
| SportsDataIO feed-contract validator | Implemented; CI-verified | `dna/feed_contract.py`; license/schema attestations, host allowlist, explicit mappings |
| Disabled feed-contract template | Implemented; CI-verified | `config/sportsdataio_nfl_feeds.json`; no guessed endpoint or mappings |
| Guarded refresh workflow | Implemented; CI-verified configuration gate | Scheduled/manual configuration check only; no live polling |
| Per-source polling runner | Implemented; prior CI-verified | `dna/polling.py`; independent cursors, partial success, durable health/alerts; live runner separately gated |
| Evidence-gated event assessment | Implemented; CI-verified | `dna/event_intelligence.py`; conflict/staleness/UNKNOWN blocks promotion; missing evidence fails closed |
| Opportunity triage | Implemented; CI-verified | Qualitative review tiers only; no projections or calibrated probabilities |
| nflverse historical contract backfill adapter | Implemented; live-source verified; nested history normalized | `dna/nflverse_contracts.py`; current public Parquet feed, selected-column reads, GSIS/OTC identity, USD conversion, provenance, year-only precision, transparent source-quality flags; raw nested history is preserved and flattened into typed `HistoricalContractEvent` rows. `SQLiteContractHistoryStore` idempotently persists parent snapshots and normalized events. Live CI parsed 32,027 parent records (1,937 active; 32,027 identities), preserved 228,945 nested entries, normalized 54,391 deduplicated events, and flagged 1,057 parent records in run #50428552503. Live source evidence remains inferred; exact signing dates are not supplied. |
| NFL-wide contract snapshot/change detection | Implemented; CI-verified | `dna/contract_monitoring.py`; provider-neutral normalized snapshots, stable player identity, contract change classification, duplicate suppression, evidence-gated boost hypotheses, descriptive pre/post usage windows with chronology and sample-size checks |
| Contract change alert integration | Implemented; CI-verified | `dna/monitoring.py`; contract changes route into the existing stable-ID operational alert pipeline; alert copy explicitly states production effects remain unproven |
| Contract event assessment | Implemented; CI-verified | `dna/contracts.py`, `tests/test_contracts.py`; evidence-gated contract, contract-year, incentive and shutdown review flags; no production projection or calibrated probability |
| Eliminated-team rookie opportunity intelligence | Assessment module and regression tests implemented; broader pipeline incomplete | `dna/rookie_opportunity.py`; only explicitly eliminated teams activate the watch; qualifies high-rated rookies by sourced pre-draft grade and/or draft capital; tracks timestamped snap share, routes, carries, targets, coaching/roster signals; duplicate-week and conflicting playoff markers are held; descriptive watch tiers only, no automatic projection adjustment. Regression tests: `tests/test_rookie_opportunity.py`. Live rookie catalog, coach-news discovery, scheduled refresh and provider-backed player identity integration remain separate gates. |
| Test suite | 156 tests passed; live injury and contract feeds parsed and normalized; Yahoo direct API checks safely skipped because protected OAuth secret is absent | [Run #50428552503](https://github.com/ejbm2001/Fantasy-System/actions/runs/50428552503), commit `a6cccabdd705cb767ca873352f4b7cb264cab39d` |
| Provider credentials and field mappings | Blocked on external access/review | Confirm commercial NFL data rights, vendor dictionary, sanitized examples, and secret configuration |
| Production polling | Not enabled | Durable protected runtime, live acceptance, rollback and monitoring remain required |
| Notification delivery | Not implemented | Requires authorized notification provider and tests |
| Public nflverse injury-report adapter | Implemented; 4,844 live 2026 rows retrieved and parsed in CI; schema aligned to actual payload; row timestamps are retrieval observations because source has no per-row timestamp | `dna/nflverse_public.py`; GitHub release metadata confirms `injuries_2026.csv` (540 KB) updated 2026-12-18 17:01:29 UTC, SHA-256 `c0499c67397953e5a17363b026df4241c98e5febce8f8775f3c494a4f71a74ca`; live payload headers were retrieved in CI: season, season_type, game_type, team, week, gsis_id, position, full_name, first_name, last_name, report_primary_injury, report_secondary_injury, report_status, practice_primary_injury, practice_secondary_injury, practice_status; 4,844 records parsed in live CI smoke run #50426232844; source contains no per-row timestamp, so rows are snapshot observations timestamped at retrieval and incremental since filtering fails closed |
| Public nflverse historical contract feed live smoke | Live-source verified | CI downloads current `contracts/historical_contracts.parquet`, reads required columns including nested `contract_history`, parses 32,027 parent records and preserves 228,945 nested history entries; 1,057 parent records carry quality flags. Values remain inferred aggregator evidence; signing precision remains year-only. |
| Yahoo matchup coverage validator | Implemented; 4 tests CI-verified | `dna/matchup_coverage.py`; requires every expected team to appear exactly once in a valid home/away pair; missing or unexpected records fail closed and are never interpreted as byes |
| Yahoo team-level schedule and league-truth resource integration | Implemented; unit-tested; live auth not verified | `dna/yahoo_schedule.py`, `dna/yahoo_api.py`, `scripts/fetch_yahoo_schedule.py`, `scripts/fetch_yahoo_truth.py`; schedule client fetches per-team matchups, while read-only truth client fetches settings, teams, standings, and each team roster, returning only hashes/timestamps (never raw roster XML). Runtime OAuth token remains external; optional live checks safely skip when `YAHOO_ACCESS_TOKEN` is absent |
| Provider-neutral usage-feed normalization | Implemented; CI-verified | `dna/usage_feed.py`; explicit nested JSON field paths, licensed/schema-review attestations, duplicate suppression, per-record rejection, provenance, and stale/future-data safeguards |
| Usage trend intelligence | Implemented; CI-verified | `dna/coaching_usage.py`; compares snap share, route participation, target share, carries, targets, red-zone and goal-line usage; enforces disjoint chronological game windows, shared metrics, future-date rejection, and stale/future/unknown evidence holds |
| Coaching-change evidence assessment | Implemented; CI-verified | `dna/coaching_usage.py`; preserves observed change separately from possible usage implication; conflicts and stale evidence are held |
| Full coaching/scheme intent model | Not implemented | Current module assesses supplied coaching signals; it does not discover coaching changes or infer scheme effects from live data |
| Matchup, market, weather engines | Not implemented | See architecture specification |
| League provider truth/isolation | Not implemented | Requires Yahoo/ESPN/Sleeper contracts and security tests |
| Win-probability model | Not implemented | Requires historical data, calibration, backtesting |
| Prediction ledger/self-learning | Not implemented | Requires immutable storage, evaluation, leakage controls |
| Merge/deployment | Not authorized | Requires explicit user approval |

| Read-only shadow test readiness plan | Implemented; documentation only | `docs/SHADOW_TEST_READINESS.md` defines per-gate pass/block states, league isolation, safe execution sequence, OAuth boundary, and explicit end-to-end go/no-go criteria |
| Fail-closed shadow readiness gate | Implemented; CI-verified | `dna/shadow_readiness.py`; requires exact league/team identity, verified settings, complete rosters/standings/player pool/schedule, fresh timestamps, and all configured NFL sources; inferred evidence produces explicit warnings, unknown/stale/empty evidence blocks readiness |
| Shadow readiness gate | Implemented; CI-verified | `dna/shadow_readiness.py`; exact league/team isolation, settings, roster/standings coverage, complete schedule, fresh timestamps, and seven required NFL evidence sources (injuries, transactions, usage, weather, markets, contracts, team context); available-player pool is an additional waiver-specific gate |

| Public stadium weather adapter | Live-source verified; transient-failure retry added; latest retry tests pending CI | `dna/weather_feed.py` queries Open-Meteo hourly temperature, precipitation probability/amount, rain, snowfall, sustained wind, gusts, and weather code for caller-supplied stadium coordinates and exact kickoff. Forecast is explicitly INFERRED, timestamps are retained, roof state is caller-supplied (never guessed), and requests outside the 16-day forecast horizon or without a close hourly sample fail closed. `scripts/check_public_weather_feed.py` exercises a live read-only forecast in CI. The adapter retries transient network and malformed/truncated JSON responses up to three bounded attempts; schema/value errors still fail immediately and closed. Open-Meteo's free API has no API key requirement for non-commercial use; commercial-use terms and attribution must be reviewed before commercial deployment.


| Public NFL transaction feed | Adapter implemented; live CI verification pending | `dna/transaction_feed.py` reads ESPN's public NFL transaction endpoint, preserves provider record ID, event timestamp, team, description, type, retrieval timestamp, and inferred provenance. It fails closed on malformed rows and explicitly marks the endpoint incomplete when its reported total exceeds the returned page; it does not pretend a partial page is a complete transaction history or infer player identity from description text. `scripts/check_public_transaction_feed.py` verifies the live endpoint in CI. ESPN's endpoint is public but undocumented and may change; do not treat it as official NFL transaction evidence.

| Public snap-count usage feed | Adapter implemented; live CI verification pending | `dna/snap_counts_feed.py` reads the current-season nflverse/PFR snap-count CSV and preserves game ID, player PFR identity, team/opponent, season/week, offense/defense/special-teams snaps and share fractions (0–1, as published). Source precision is week/game ID plus retrieval time; no kickoff timestamp is fabricated. Evidence is inferred. This is a useful usage input, not a complete target-share/carry-share/route-participation model. `scripts/check_public_snap_counts_feed.py` performs a live CI smoke check. |

| Yahoo normalized truth parser | Implemented; unit verification pending | `dna/yahoo_truth.py` parses league scoring/roster settings, all 12 team keys, standings rows, and every team roster into typed player records. `YahooFantasyReadOnlyClient.fetch_normalized_league_truth` retrieves these resources and stores only hashes/timestamps in audit output; `scripts/fetch_yahoo_normalized_truth.py` also validates team-by-team schedule coverage. Cross-league keys, incomplete teams/standings/rosters, missing settings, and malformed responses fail closed. Direct live execution still requires the protected OAuth secret. |

| Public NFL transaction feed | Adapter implemented; live pagination verification pending | `dna/transaction_feed.py` parses ESPN's observed payload (`date`, `description`, `team.abbreviation`); the feed has no stable transaction ID/type in the observed schema, so D.N.A. derives a stable hash and conservative description classification, both marked inferred. It requests 500 records per page, validates page index/count metadata, and requires all reported records with no structurally rejected rows before declaring complete. Source rows with blank descriptions are retained as unclassified with an explicit missing-description flag. Live smoke has confirmed 2,616 total rows and 25 rows on the default first page; the paginated adapter still needs CI verification. |

| Public NFL market-line feed | Adapter implemented; live CI verification pending | `dna/market_feed.py` reads ESPN scoreboard odds for a requested NFL season/week and preserves event IDs, kickoff timestamps, home/away teams, provider, current spread, total, moneylines, and over/under prices. Handle and ticket percentages remain nullable and are populated only if the provider explicitly supplies them; no opening line or movement is fabricated. Feed completeness requires odds coverage for every event in the requested week. `scripts/check_public_market_feed.py` smoke-tests the current season/week. Evidence is inferred; endpoint is undocumented. |

| Recent snap-share trend intelligence | Implemented; CI verification pending | `dna/snap_usage.py` compares each player's last three recorded appearances by PFR ID and team, separately tracking offensive, defensive, and special-teams share. It never converts an absent game into zero and holds duplicate-week or undersized samples. Signals are descriptive increasing/decreasing/stable labels, not projections or probabilities. |

| Current NFL stadium registry and weather join | Registry live-verified; join currently partial under intermittent weather-provider failure | `dna/stadium_registry.py` maps current NFL teams to stadium coordinates and classifies fixed/open/retractable roof structure. The `LV` abbreviation is explicitly aliased to the registry's legacy `OAK` key and covered by a regression test. Retractable roof state is never guessed. `dna/weather_orchestrator.py` joins ESPN venue/city/state to the current home stadium, forecasts only pregame games, skips in-progress/completed games, and fails closed on neutral/alternate venue mismatch or incomplete market/registry coverage. Live join previously returned 15/16 forecasts; the remaining Minneapolis/U.S. Bank Stadium request failed at the external Open-Meteo transport/JSON layer. The adapter now retries transient transport and truncated-JSON failures up to three attempts; retry regression tests are added. Full post-fix live verification is pending. |

| Observed sportsbook line history | Implemented; CI verification pending | `dna/market_history.py` stores timestamped provider-specific spread, total, handle, and ticket snapshots idempotently in SQLite. It reports movement only after at least two observations and labels the baseline `first_observed`, never the bookmaker's true opening line. Handle and ticket percentages remain separate nullable values. |

| Two-league read-only shadow preflight runner | Implemented; authenticated execution blocked by missing protected Yahoo token | `scripts/run_shadow_preflight.py` retrieves public NFL sources once, then evaluates Return of the Masters and House of Pain in separate Yahoo truth/schedule snapshots. It prints only blockers, warnings, counts, and source keys; no roster names, raw XML, tokens, or provider writes. It is wired into CI and safely skips when `YAHOO_ACCESS_TOKEN` is absent. It performs readiness evaluation only; it does not yet generate fantasy lineup projections or win probabilities. |

| Weekly player opportunity stats | Adapter and trend engine implemented; live CI verification pending | `dna/player_stats_feed.py` ingests weekly carries, targets, receptions, yards, target share, air-yards share, and WOPR with week-level precision. `dna/player_usage.py` computes recent target/carry usage trends without imputing missing games or values; unresolved GSIS identities are excluded from player joins. Combined usage readiness now requires both this feed and snap participation. Routes, red-zone/goal-line opportunities, and direct team carry-share remain outstanding. |

| Transaction-to-roster identity resolution | Implemented; CI verification pending | `dna/transaction_resolution.py` matches ESPN transaction descriptions only when exactly one full rostered-player name appears as an exact normalized substring in the isolated Yahoo league's rosters. Ambiguous/unmatched descriptions are held; no fuzzy identity or cross-league matching is allowed. The preflight reports resolved/ambiguous/unmatched counts separately for each league. |

| NFL team standings and playoff context | Adapter implemented; live CI verification pending | `dna/team_standings_feed.py` reads ESPN's v2 standings endpoint and normalizes all 32 teams' W/L/T, win percentage, points for/against, seed, games behind, streak, and explicit clinch/elimination markers when supplied. Missing clinch/seed-lock data remains unknown; no rest/shutdown conclusion is inferred from a playoff seed alone. Team context is now a required shadow-readiness source. |

| NFL team motivation / shutdown watch | Implemented; CI verification pending | `dna/team_motivation.py` converts only explicit standings clinch/elimination markers into watch signals. A playoff clinch is not treated as a locked seed or rest decision; elimination is not treated as proof of reduced player effort. Conflicting markers are held. No player projection adjustment is made from standings alone. |

| Yahoo custom scoring ID decoding | Implemented; CI verification pending | Read-only client now retrieves the official game `stat_categories` resource and maps each league `stat_id` modifier to a named category, display label, and position type. Missing or mismatched IDs block truth normalization. Yahoo roster parsing also retains NFL team abbreviation for exact player-stat joins. |

| Yahoo league-scored historical player points | Implemented; authenticated live verification pending | `YahooFantasyReadOnlyClient.fetch_weekly_player_points` requests past weekly player points in the exact league scoring context, preserves zero vs missing, hashes payloads, and rejects cross-league/unrequested player keys. `dna/yahoo_projection_baseline.py` builds a low-confidence rolling actual-points baseline from the last three observed appearances. This is not a future projection or calibrated win probability. |

| Immutable prediction ledger and calibration store | Implemented; CI verification pending; not yet fed by live prediction engine | `dna/prediction_ledger.py` stores league-isolated matchup predictions with deterministic IDs, input hashes, model version, confidence, and immutable contents. Outcomes are append-only revisions requiring explicit correction notes. Calibration summary computes score MAE, Brier score, and win accuracy. No matchup prediction engine currently writes records, so no calibration claim is made. |

| Target-week current-lineup matchup baseline | Implemented; authenticated live verification pending | `dna/matchup_baseline.py` sums each currently selected starter's last-three-game Yahoo actual-point average under that exact league's scoring. It reports a home/away baseline margin only when every active starter has sufficient history and the full target-week matchup schedule is covered. It explicitly emits no win probability and does not optimize or change lineups. The preflight now requires complete baselines for every target-week matchup. |

## Verification notes

- Event assessments are conservative evidence summaries, not player-status adjudications or fantasy recommendations.
- Conflicts, stale evidence, and UNKNOWN evidence place events/candidates on hold.
- Opportunity tiers are qualitative queue ordering, not probabilities, projections, start/sit calls, or waiver claims.
- Contract assessment flags are hypotheses/review signals, not production effects; unverified, stale, or unknown evidence cannot promote a signal.
- Usage trends are descriptive changes across supplied game windows; even verified statistics yield an inferred role implication, not verified future usage. Windows must be disjoint and chronological, and future-dated observations are rejected.
- Coaching assessments evaluate provenance/freshness/conflicts of supplied signals; they do not autonomously discover coaching intent or prove its fantasy impact.
- Yahoo team-level schedule parser and authenticated HTTP client use injected transport in tests. No live authenticated Yahoo API request has been made because this repository runtime has no Yahoo OAuth access token; never store tokens in source or ask users to paste them into chat.\n- The current nflverse historical contract Parquet payload has been retrieved and parsed by GitHub Actions: 32,027 parent records, 228,945 nested history entries, and 54,391 deduplicated typed contract events in run #50428552503. Source-quality anomalies (including guarantees exceeding total value and future/unknown signing years) are preserved with explicit flags rather than silently discarded. The feed remains inferred evidence and reports only year-level signing precision.
- The current nflverse injury CSV payload has been retrieved and parsed by GitHub Actions: 4,844 records in run #50426232844. Report rows have no source timestamp and are therefore snapshot observations, not exact injury-event times; `since` filtering fails closed.
- The feed-contract validator requires explicit licensed/schema review and rejects unapproved endpoints or mappings.
- The scheduled workflow remains configuration-only. The protected runner requires separate live-acceptance and durable database gates.
- Secrets remain runtime-only; never paste API keys into chat, source files, tests, or logs.
- Do not report calibrated probabilities until calibration and backtesting support them.
- Do not merge or deploy without explicit user approval.


## 2026-12-19 verification update

- Commit `2e2599a5400cab799b97755f7c66381cd152050e`: GitHub Actions concurrency changed to queue same-branch verification runs rather than cancelling the in-flight run on every push.
- Commit `9bcf4e8fe5126ac4d822d1789673ef37166a341f`: add explicit `LV -> OAK` stadium alias and Raiders stadium regression coverage. This addresses the legacy registry abbreviation mismatch; it did not address the later independent transient Open-Meteo failure.
- Commit `3021ca0728aa0b061e08762c9e41a6296d4a37dc`: add bounded retry for transient Open-Meteo transport/JSON failures.
- Commit `15e2e73d626e909421d2f839b1a76eb64a7c0c33`: add retry success/exhaustion regression tests. CI run #50439199359 was queued at ledger update time; complete post-fix verification is pending.
- CI run #50438953754 on commit `9bcf4e8`: 323 unit tests passed; public injury, contract, weather single-game, player stats, snap counts, transactions, market lines, standings, and stadium registry checks passed. Full game-weather join was partial (15/16) due a transient Open-Meteo request/JSON failure for Minnesota/Washington. Yahoo live preflight safely skipped because `YAHOO_ACCESS_TOKEN` is not configured.
- CI run #50438962209 was an older run on commit `50c0842`; it failed the same full weather join and does not verify the retry change.
- The public market feed smoke test reported 16 events/16 odds lines, but zero handle-percentage and ticket-percentage records. These market-flow inputs are unavailable from this source and must remain unknown, not inferred.
- ESPN standings smoke test returned all 32 teams, but zero explicit clinch markers and zero explicit elimination markers. The rookies-on-eliminated-teams workflow therefore cannot activate from this feed alone; it must fail closed until reliable playoff elimination evidence is integrated.
- The current CI runner's Yahoo token is absent. No authenticated roster, scoring, standings, waiver pool, or team schedule data has been verified for either user's Yahoo league. The user must configure the protected `YAHOO_ACCESS_TOKEN` GitHub Actions secret via repository settings; never paste the token into chat or commit it.
- No full D.N.A. fantasy projection, matchup win-probability, lineup optimizer, calibrated prediction ledger loop, rookie catalog discovery, automated coach-news discovery, production scheduler, or notification delivery has been demonstrated as live-ready. No merge or deployment performed.


## Historical integration-branch release-gate snapshot — 2026-12-30

This section records the pre-merge integration state. The current mainline state is recorded in the post-merge verification section below.

- The provider ingestion, market-history, NFLverse player stats/contracts, Yahoo schedule/truth/scoring, transaction-resolution, and read-only shadow-readiness modules have been reconciled into the integrated branch.
- Model-version chronological calibration and counterfactual regret auditing are included.
- Post-merge mainline GitHub Actions run [52754581732](https://github.com/ejbm2001/Fantasy-System/actions/runs/52754581732) passed: **1,452 tests passed, 9 skipped, 1 warning, 37 subtests passed** on each of Python 3.11 and 3.12.
- API smoke, Ruff lint/format, dependency audit, PostgreSQL immutability, and backup/restore passed. All 17 append-only triggers were preserved.
- This does not prove live Yahoo access, paid-provider entitlement, calibrated win probability, or production operation. The nine intentional skips in the SQLite matrix are PostgreSQL-only tests; all nine passed in the dedicated PostgreSQL job. The single remaining warning is an upstream Starlette/httpx deprecation. Real OAuth, provider identity validation, result-finality/correction policy, two-user manual acceptance, and prospective calibration remain release gates.

The historical offline acceptance plan and results are preserved in `OFFLINE_LIVE_TEST_PLAN.md` and `OFFLINE_ACCEPTANCE_RESULTS_2026-12-19.md`.

- The nine intentional skips in the SQLite matrix are PostgreSQL-only immutability tests; the dedicated PostgreSQL job reran all nine and passed. The single remaining test warning is an upstream Starlette/httpx deprecation from FastAPI's test client.


## Post-merge mainline verification — 2026-12-30

- Main merge commit: `45c668ca44444405a334feabf804780a5147dbd6`, merged through [PR #43](https://github.com/ejbm2001/Fantasy-System/pull/43).
- Post-merge main CI [run 52754581732](https://github.com/ejbm2001/Fantasy-System/actions/runs/52754581732) passed all four jobs.
- Python 3.11 and 3.12 each: **1,452 passed, 9 skipped, 1 warning, 37 subtests passed**.
- The nine skips in the SQLite matrix are database-specific; the dedicated PostgreSQL job ran both suites and passed **all 9 PostgreSQL immutability tests**.
- PostgreSQL backup/restore passed and preserved all 17 append-only triggers. Dependency audit, Ruff, migrations, and API smoke passed.
- Public NFLverse live-feed smoke [run 52754209720](https://github.com/ejbm2001/Fantasy-System/actions/runs/52754209720) passed: 26,506 player records imported; 3 GSIS rows remained unmatched. 2025 Week 18 returned 1,066 player-week rows and 2026 Week 15 returned 1,099. Both previews reported `scoring_performed: false` and `writes_performed: 0`. No predictions were seeded in the disposable database, so this validates retrieval and safe preview, not scoring accuracy.

**Still not production:** Yahoo developer approval/OAuth, paid-feed credentials/entitlements, complete canonical identity coverage, authoritative result finality/corrections, prospective probability calibration, and operator-run tenant-isolation acceptance remain outstanding. No Yahoo roster write or deployment has occurred.


## 2026-12-30 identity quarantine and operator acceptance update

- PR #49 remains **open, draft, and unmerged**. Its latest reviewed head is `9d05d7a51c8d1b109eef7d3dbd5391b14a0a9d9b`; do not merge or deploy without explicit approval.
- Public fantasy-platform player IDs are stored as quarantined candidate records, not resolver-visible crosswalks. Exact GSIS anchors, provider-ID collision detection, unknown-anchor rejection, explicit human approval, and append-only approval records are covered by tests.
- Candidate-batch identity now includes source URL, upstream revision token, and canonical row content. Row-order-only replays remain idempotent; a changed upstream revision creates a distinct auditable batch.
- The operational sync now records the upstream HTTP ETag when available, Last-Modified otherwise, and a SHA-256 content digest as a fallback. The revision token is persisted with the batch and emitted in the sanitized sync summary. This is an HTTP validator/content revision marker, not a claimed upstream Git commit SHA.
- PostgreSQL backup/restore verification was extended to include the three identity-candidate tables and their immutable triggers.
- Added `docs/OPERATOR_ACCEPTANCE_CHECKLIST.md` for the two-account/two-league isolation run, provider-truth checks, identity review, prediction proof, and explicit release gates.
- Automated acceptance on earlier PR #49 head `6f3178886dfdba2035563ac21529a6aa26c715c6`: Python 3.11/3.12 test suites passed (1,458 passed per matrix); PostgreSQL immutability suite passed 9/9; backup/restore preserved all 20 immutable triggers; dependency audit passed. This evidence predates the latest ETag/Last-Modified integration and must not be used as verification of the newer head.
- Latest head CI run `52792966317` was queued when this entry was written. Recheck exact-head CI before treating these additional changes as verified.

**Still blocked on external/operator inputs:** separately deployed staging environment and short-lived staging JWT; two independent test accounts/provider connections; Yahoo app approval and Fantasy Sports entitlement; paid-provider entitlement/data-rights review; authoritative final-results/correction policy; prospective real-game probability calibration. No live Yahoo import, paid feed activation, production operation, roster write, or deployment is claimed.


## 2026-12-30 CI follow-up — revision-aware identity feed

- Follow-up commit `3064a3291ea5ec2ee7de601a2d33c4e9eb80f529` corrected the CSV newline fixture. On that head, both Python matrices passed **1,459 tests**, migrations passed, API smoke passed (37 documented OpenAPI paths and bearer-token checks), Ruff lint passed, dependency audit passed, and PostgreSQL immutability plus backup/restore passed. The only failure was Ruff formatting in `app/integrations/nflverse_player_directory.py`.
- Formatting was corrected in commit `6adebc1b03ecd94a582663ee9ca69dd921d9fb9e`.
- Exact-head validation is pending: Python quality run [52794133184](https://github.com/ejbm2001/Fantasy-System/actions/runs/52794133184) and read-only live-feed run [52794133191](https://github.com/ejbm2001/Fantasy-System/actions/runs/52794133191) were queued and subsequently observed in progress. Do not mark the formatting correction or live-feed check verified until both workflows reach terminal status and their logs are reviewed.
- PR #49 remains draft, open, and unmerged. No merge, deployment, Yahoo roster write, or production activation is authorized or claimed.
