# D.N.A. Development Completion Ledger

**Branch:** `dna/anticipatory-intelligence-engine`
**Baseline:** The default branch is a minimal README. Development remains isolated on the feature branch.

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
| Shadow readiness gate | Implemented; CI-verified | `dna/shadow_readiness.py`; exact league/team isolation, settings, roster/standings coverage, complete schedule, fresh timestamps, and six required NFL evidence sources (injuries, transactions, usage, weather, markets, contracts); available-player pool is an additional waiver-specific gate |

| Public stadium weather adapter | Implemented; CI/live-source verification pending | `dna/weather_feed.py` queries Open-Meteo hourly temperature, precipitation probability/amount, rain, snowfall, sustained wind, gusts, and weather code for caller-supplied stadium coordinates and exact kickoff. Forecast is explicitly INFERRED, timestamps are retained, roof state is caller-supplied (never guessed), and requests outside the 16-day forecast horizon or without a close hourly sample fail closed. `scripts/check_public_weather_feed.py` exercises a live read-only forecast in CI. Open-Meteo's free API has no API key requirement for non-commercial use; commercial-use terms and attribution must be reviewed before commercial deployment.


| Public NFL transaction feed | Adapter implemented; live CI verification pending | `dna/transaction_feed.py` reads ESPN's public NFL transaction endpoint, preserves provider record ID, event timestamp, team, description, type, retrieval timestamp, and inferred provenance. It fails closed on malformed rows and explicitly marks the endpoint incomplete when its reported total exceeds the returned page; it does not pretend a partial page is a complete transaction history or infer player identity from description text. `scripts/check_public_transaction_feed.py` verifies the live endpoint in CI. ESPN's endpoint is public but undocumented and may change; do not treat it as official NFL transaction evidence.

| Public snap-count usage feed | Adapter implemented; live CI verification pending | `dna/snap_counts_feed.py` reads the current-season nflverse/PFR snap-count CSV and preserves game ID, player PFR identity, team/opponent, season/week, offense/defense/special-teams snaps and percentages. Source precision is week/game ID plus retrieval time; no kickoff timestamp is fabricated. Evidence is inferred. This is a useful usage input, not a complete target-share/carry-share/route-participation model. `scripts/check_public_snap_counts_feed.py` performs a live CI smoke check. |

| Yahoo normalized truth parser | Implemented; unit verification pending | `dna/yahoo_truth.py` parses league scoring/roster settings, all 12 team keys, standings rows, and every team roster into typed player records. `YahooFantasyReadOnlyClient.fetch_normalized_league_truth` retrieves these resources and stores only hashes/timestamps in audit output; `scripts/fetch_yahoo_normalized_truth.py` also validates team-by-team schedule coverage. Cross-league keys, incomplete teams/standings/rosters, missing settings, and malformed responses fail closed. Direct live execution still requires the protected OAuth secret. |

| Public NFL transaction feed | Adapter implemented; live pagination verification pending | `dna/transaction_feed.py` parses ESPN's observed payload (`date`, `description`, `team.abbreviation`); the feed has no stable transaction ID/type in the observed schema, so D.N.A. derives a stable hash and conservative description classification, both marked inferred. It requests 500 records per page, validates page index/count metadata, and requires all reported records with no rejected rows before declaring complete. Live smoke has confirmed 2,616 total rows and 25 rows on the default first page; the paginated adapter still needs CI verification. |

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
