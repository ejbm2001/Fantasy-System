# D.N.A. Read-Only Shadow Test Readiness

## Purpose

Run D.N.A. against real, timestamped NFL and fantasy-league data without
changing a Yahoo lineup, roster, waiver claim, trade, or league setting. A
shadow run observes and records; it never executes a fantasy transaction.

## Current gate status

| Gate | Status | Evidence / limitation |
|---|---|---|
| Automated regression suite | PASS | 139 unit tests passed in GitHub Actions run [#50427458734](https://github.com/ejbm2001/Fantasy-System/actions/runs/50427458734). |
| Public NFL injury source | PASS, limited | Live 2026 nflverse injury CSV parsed 4,844 records in the same CI run. Rows are inferred aggregator evidence; source has no per-row report timestamp, so retrieval time is not the injury-report time. |
| Historical contract adapter | LIVE SOURCE VERIFIED + NORMALIZED, INFERRED EVIDENCE | Current Parquet feed parsed 32,027 parent records, preserved 228,945 nested entries, and normalized 54,391 deduplicated typed contract events (1,937 active parent records; 1,057 quality-flagged records) in CI run #50428552503. Signing precision remains year-only. |
| Yahoo schedule and truth-resource clients | UNIT TESTED ONLY | Authenticated read-only clients fetch per-team schedules plus league settings, teams, standings, and every roster; truth-resource output contains only hashes/timestamps. Direct live requests are still skipped because the protected OAuth secret is absent. |
| Yahoo live schedule retrieval | BLOCKED | CI reports a safe skip because protected GitHub Actions secret `YAHOO_ACCESS_TOKEN` is not configured. Flaim's separate OAuth token is not exposed to this repository. |
| Full league truth snapshot | NOT READY | `dna/shadow_readiness.py` now enforces exact league truth plus seven default NFL evidence gates (injuries, transactions, usage, weather, markets, contracts, team context). The available-player pool is an additional required gate for waiver/add-drop shadow runs. The repository does not yet perform a single authenticated run that joins fresh Yahoo rosters, settings, standings, and complete matchup coverage. |
| Shadow lineup/matchup predictions | NOT READY | The fail-closed readiness gate is implemented and tested; decision orchestration, scoring integration, and a full end-to-end prediction run have not been acceptance-tested. |
| Prediction ledger/calibration | NOT READY | No validated end-to-end prediction persistence, outcome scoring, or calibration results yet. |


| Stadium weather | Adapter implemented; live CI verification pending | `dna/weather_feed.py` retrieves hourly temperature, precipitation, rain/snow, sustained wind, gusts, and weather code for a supplied stadium coordinate and kickoff time. Forecast evidence is inferred; roof status and stadium coordinates must be supplied from validated game/stadium data. `scripts/check_public_weather_feed.py` performs a live read-only smoke request. This is not yet wired to a verified NFL schedule/stadium registry or to player scoring. |


| NFL transactions | Adapter implemented; live CI verification pending | `dna/transaction_feed.py` reads ESPN's public NFL transaction endpoint. It preserves source IDs, event dates, team, transaction type, description, and inferred provenance. A paginated/partial response remains incomplete and blocks full transaction readiness; player identity is not guessed from prose. This public endpoint is undocumented, so it is not equivalent to an official NFL transaction feed. |

| Player usage | Snap-count adapter implemented; live CI verification pending; usage intelligence incomplete | Current-season nflverse/PFR snap counts provide game-level offense/defense/special-teams participation with week-granular source precision and inferred provenance. They do not supply route participation, target share, carry share, red-zone usage, or goal-line usage. Full usage intelligence still requires those complementary inputs and identity-safe joins. |

| Yahoo normalized truth parser | Implemented; unit verification pending | `dna/yahoo_truth.py` parses league scoring/roster settings, all 12 team keys, standings rows, and every team roster into typed player records. `YahooFantasyReadOnlyClient.fetch_normalized_league_truth` retrieves these resources and stores only hashes/timestamps in audit output; `scripts/fetch_yahoo_normalized_truth.py` also validates team-by-team schedule coverage. Cross-league keys, incomplete teams/standings/rosters, missing settings, and malformed responses fail closed. Direct live execution still requires the protected OAuth secret. |

| NFL transactions | ESPN feed schema live-observed; full pagination verification pending | ESPN's live response currently reports 2,616 transactions, with date, description, and team abbreviation fields but no stable ID or explicit type. The adapter derives stable IDs and descriptive event classes as inferred, and fails closed unless every reported page is retrieved. This is not official NFL transaction evidence. |

| Betting market lines | Adapter implemented; live CI verification pending | ESPN current-week odds parser supplies spread, total, moneylines, and over/under prices when present. It separately tracks explicit handle/ticket percentage fields and leaves them unknown when absent. No opening-line movement or handle/ticket values are inferred from unrelated fields. Current source is inferred and undocumented; completeness requires odds for every event in the requested week. |

| Recent snap-share trends | Implemented; CI verification pending | Three-appearance descriptive trends are computed from PFR IDs and team-specific records. Shares are source fractions from 0 to 1. Missing appearances are not treated as zero; the feed remains incomplete if any source rows are rejected. Targets, routes, carries, and red-zone/goal-line touches remain separate missing usage dimensions. |

| Stadium-to-game weather integration | Implemented; live CI verification pending | Current stadium registry maps all 32 NFL teams to coordinates. Weather orchestration joins the ESPN venue/city/state against the home stadium before fetching kickoff forecasts. Retractable roof structure is distinct from actual roof position; actual state remains unknown without a game-time source. Completed/in-progress games are skipped; neutral/alternate venues fail closed until explicitly mapped. |

| Observed market movement history | Implemented; CI verification pending | SQLite persists timestamped provider-specific line snapshots and calculates spread/total changes after two or more observations. First observed line is not mislabeled as bookmaker opening line. Handle and ticket percentage values remain independent nullable fields. |

| Full two-league preflight runner | Implemented; not live-authenticated | `scripts/run_shadow_preflight.py` collects public NFL evidence once and independently evaluates each Yahoo league's normalized settings, roster, standings, and team-level schedule. The runner is read-only and redacts raw provider payloads. It is wired into CI but skips until the protected Yahoo OAuth secret is configured. Even after readiness passes, a separate end-to-end prediction/ledger acceptance test remains required. |

| Usage completeness | Snap counts plus weekly player stats required | The usage gate now requires both game-level snap participation and weekly box-score/opportunity stats (targets, carries, target share, air-yards share, WOPR). Both feeds must be complete. Route participation, red-zone/goal-line usage, and team carry-share are still not supplied by these two feeds. |

| Transaction identity linkage | Implemented; CI verification pending | Transaction descriptions link to a Yahoo roster player only on one exact unique full-name match within that league. Unmatched and ambiguous records remain held. This prevents team-level ESPN transaction text from becoming a player-specific fantasy recommendation without identity evidence. |

| NFL team context / playoff motivation | Implemented; live CI verification pending | Current ESPN standings are required for all 32 NFL teams. Explicit playoff-clinch/elimination markers are retained only when provided; a seed alone does not prove a locked seed, bye, or starter-rest plan. Team motivation and shutdown signals remain unconfirmed unless supported by current standings plus official team/player status evidence. |

| Team shutdown / rest intelligence | Conservative explicit-marker watch implemented; CI verification pending | The system distinguishes confirmed playoff clinch, elimination, conflicting markers, and unknown. It does not equate a clinch with a locked seed or a rest plan, nor elimination with player shutdown. Any production/usage change still requires current team/player news and observed role evidence. |

| Yahoo custom scoring normalization | Implemented; CI verification pending | Yahoo game stat categories are retrieved separately and joined to league stat modifiers. The normalized truth object now exposes named scoring rules; missing category IDs block readiness rather than leaving numeric-only scoring settings. A live preflight must also cross-check at least 10 historical Yahoo player-point totals against the exact league modifiers with zero mismatches. Roster players also retain their NFL team abbreviation when supplied. |

| Historical scoring baseline | Implemented; authenticated live verification pending | The preflight requests up to four prior weeks of Yahoo player points in each league's scoring context and builds a three-appearance rolling actual-points baseline. Missing points are not treated as zero. The result is explicitly a low-confidence historical baseline, not a player projection or recommendation. At least 10 player-week stat payloads must recompute to Yahoo's reported points with zero mismatches before readiness can pass. |

| Prediction ledger / calibration | Storage implemented; end-to-end prediction feed not implemented | SQLite ledger supports immutable matchup prediction records, append-only outcome corrections, and score MAE/Brier/accuracy metrics. It is not considered operational until a validated D.N.A. matchup model writes predictions and real outcomes are recorded. |

| Target-week matchup shadow baseline | Implemented; authenticated live verification pending | The runner compares current selected lineups using rolling actual Yahoo points under each league's scoring. Every active starter must have a three-appearance baseline and every target-week matchup must be present. These are descriptive baselines only—not calibrated future projections, optimized lineups, win probabilities, or start/sit recommendations. |

## League isolation contract

These are two separate data domains and must be executed as separate runs:

- Return of the Masters: `470.l.131831`, expected team IDs `1..12`.
- House of Pain: `470.l.1308208`, expected team IDs `1..12`.

Never combine team keys, settings, rosters, matchup rows, player availability,
or evidence snapshots across these leagues. The matchup coverage validator
requires every expected team to appear exactly once in a valid matchup pair;
missing records are not byes.

## Safe execution sequence

1. Run the unit suite and both public nflverse injury and contract-feed smoke checks.
2. Run the Yahoo schedule client independently for each league, requesting
   every team and each target week. Reject incomplete responses.
3. Retrieve and validate league settings, rosters, standings, player
   availability, and transactions from the provider. Attach source and
   retrieval time to each snapshot.
4. Normalize NFL injury, transaction, contract, usage, weather, and market
   evidence. Preserve each source's timestamp precision and evidence status.
5. Run the decision safety gate. Any missing league truth, stale evidence,
   source conflict, or unknown status blocks the affected recommendation.
6. Produce a shadow-only report. Do not call provider write endpoints.
7. Persist the exact input snapshot, model/config version, recommendation,
   confidence, uncertainty, and later outcome in an immutable prediction
   ledger before evaluating accuracy.

## Yahoo runtime authentication

The optional CI step reads a protected Actions secret named
`YAHOO_ACCESS_TOKEN`. The token is runtime-only and must never appear in
source, logs, chat, or artifacts. The CI step is deliberately skipped when the
secret is absent. Flaim's OAuth credential is held by its separate connector
and is not available to this repository's process.

To enable the direct client, configure the token through GitHub's repository
Settings → Secrets and variables → Actions, then run the workflow on this
branch. Do not paste a token into ChatGPT. The client requests only Yahoo
team-level matchup reads; it does not write league data.

## Explicit go/no-go rule

D.N.A. is **not end-to-end live-shadow ready** until one run completes all
league-truth, NFL-evidence, matchup-coverage, decision-safety, and prediction
ledger gates for Return of the Masters, followed by a separate complete run
for House of Pain. Passing unit tests or downloading one public NFL feed is
not equivalent to a complete fantasy decision test.

No merge, deployment, paid data subscription, or provider write action is
part of this readiness work.

## 2026-12-19 acceptance-hardening update

- The offline acceptance-hardening branch now verifies the Yahoo-free preflight path: when the protected token is absent, it exits safely, records ready=false, performs zero provider writes, and reports no leagues as ready.
- The fail-closed readiness gate now requires the target week's actual schedule to contain exactly one matchup appearance for every expected team, exactly team_count / 2 matchups, and a baseline count equal to the schedule count. A merely nonempty schedule is insufficient.
- Regression coverage includes cross-league isolation, scoring-validation sample/mismatch/incomplete blockers, future timestamps, duplicate sources, mismatched schedule team sets, incomplete/duplicated target-week matchups, and schedule/baseline count disagreement.
- Verification on commit 5976bae28b1135b68c0910189f39144076a65478: 335 unit tests passed; source compilation passed. Run #50554261224.
- Verification on commit 800d07afc656bc0b27381ad031d5864d94e60821: full unit suite passed after adding baseline-to-schedule count reconciliation. Run #50554313962.
- Authenticated Yahoo execution remains blocked until the repository's protected YAHOO_ACCESS_TOKEN secret is configured. No live Yahoo league data was accessed by these offline runs.
- These checks establish offline readiness-gate safety only. They do not establish live fantasy projections, win probabilities, optimized lineups, or calibrated prediction performance.
