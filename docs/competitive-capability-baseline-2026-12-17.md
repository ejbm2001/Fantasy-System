# Competitive Capability Baseline — 2026-12-17

**Research date:** 2026-12-17  
**Purpose:** Initial public-source capability snapshot for the permanent D.N.A. Competitive Intelligence Benchmark.  
**Caution:** Competitor features below are vendor-described capabilities, not independent performance validation. D.N.A. labels describe repository evidence, not a production-ready product.

## Evidence labels used in this snapshot

- **Vendor-described:** Appears on a current official vendor page or support document.
- **D.N.A. code present:** A module, model or test exists in the development repository.
- **Fixture/CI tested:** Automated tests exercise the behavior; this is not live-provider validation.
- **Live verified:** Successfully exercised with an authorized live provider. No such broad end-to-end NFL/Yahoo verification is claimed in this baseline.
- **Outcome validated:** Independently measured against real outcomes at an adequate sample size. Not yet established for D.N.A.

## Public capability comparison

| Platform | Publicly described strengths | Competitive implication for D.N.A. |
|---|---|---|
| FantasyPros / MyPlaybook | Multi-host league sync; start/sit; waiver and trade assistants; league analysis; consensus rankings/projections; roster comparisons; player news. FantasyPros' 2026 MCP documentation also lists league settings/rosters, player ownership, power rankings, playoff odds, matchup win probability, start/sit, trade and waiver tools. | The most important all-around competitor. D.N.A. must match league-sync breadth and practical in-season tools, then differentiate through evidence provenance, opponent transaction reasoning and transparent decision proof. Matchup win probability alone is not unique. |
| RotoWire | Weekly and rest-of-season projections; matchup and weather context; custom scoring formats; vendor states projections update daily and sometimes multiple times per day, including after inactives or breaking news. | Strong projection/news benchmark. D.N.A. must prove freshness and projection accuracy, not merely claim richer context. |
| Yahoo Fantasy | Consensus projections from industry providers; Yahoo Fantasy Plus offers ceiling/floor and customizable projections, Draft Scout, Assistant GM, Trade Hub and player recommendations in Research Assistant. | Yahoo is both an initial integration target and a competitor. D.N.A. must import exact league truth and provide better decisions than Yahoo's built-in tools. |
| Sleeper | Free, ad-free league platform; customizable scoring, roster and playoff rules; in-league chat; rolling, reverse-standings and FAAB waivers; trade center. | A strong league-management and mobile UX benchmark. D.N.A. should integrate with platforms rather than attempt to replace every league-host function at launch. |
| ESPN Fantasy | Mobile league management, rosters, lineups, live scoring, transactions, standings, news and alerts; ESPN's 2025 redesign described dynamic roster actions and live in-game projections. | Benchmark for polished mobile workflow, alerts and live matchup experience. |
| 4for4 | LeagueSync; weekly custom start/sit advice; trade evaluator; snap, touch and target participation tools; stats browser; injury/practice notes; waiver look-ahead and team-defense planner; IDP coverage. | Particularly strong benchmark for usage/participation data and weekly assistant workflow. D.N.A. must operationalize usage evidence and provide verified waiver-pool rankings. |
| PlayerProfiler | Daily rankings; advanced player metrics; weekly projections; defensive strength/weakness, WR/CB matchups, weather and sportsbook data; seasonal, dynasty and IDP-oriented coverage. | Benchmark for advanced player analytics and matchup context. D.N.A. must validate whether added contextual signals improve decisions beyond standard projections. |

## D.N.A. repository evidence snapshot

Based on the development repository and the current feature branch audit:

| Capability | Current evidence | Remaining boundary |
|---|---|---|
| Evidence provenance, freshness and conflict handling | Code and automated tests exist | Live provider source authenticity and production operation remain |
| Immutable prediction and outcome records | Code and CI history exist on earlier verified acceptance work | Adequate real-world sample, production scoring and calibrated reports remain |
| Start/sit counterfactual comparison | Calculation and capture modules/tests exist | Trusted server-derived evidence/eligibility and live projection integration remain |
| Waiver add/drop and horizon evaluation | Decision capture/scoring code and tests exist | Complete live waiver pool, acquisition verification and real-world value history remain |
| Opponent transaction intelligence | Normalization and analysis modules/tests exist | Provider completeness, live refresh and verified multi-platform coverage remain |
| Strategic blocking acquisition | Cost-aware opponent-need and roster-capacity models/tests exist | Real roster/waiver truth must be live and verified; no automatic transaction |
| NFL event, coaching and player/team cascade intelligence | Analysis modules and fixture tests exist | Live ingestion, freshness, conflict resolution and demonstrated predictive value remain |
| Current/upcoming matchup planning | Planning contract and tests exist | Scenario simulation, reliable projections and calibrated win probability remain |
| Yahoo integration | OAuth/import implementation is fixture-tested on earlier branch work | App approval/credentials, real consent/import, settings reconciliation and roster eligibility verification remain |
| ESPN/Sleeper integration | No production-ready D.N.A. adapter verified in this audit | Provider adapters, permissions and end-to-end tests remain |

## Strategic conclusions

1. **Do not position win probability, league sync, start/sit, waiver or trade tools as unique by themselves.** Established competitors already advertise versions of these capabilities.
2. **The strongest potential D.N.A. differentiation is the decision evidence chain:** exact league truth, source/timestamp/conflict handling, opponent-aware transaction strategy, counterfactual costs, immutable pre-decision snapshots and transparent correction history.
3. **That differentiation is not proven until live integrations work and outcome metrics demonstrate value.**
4. **Match FantasyPros' workflow breadth over time:** league sync, roster/ownership, start/sit, waivers, trades, playoff context and mobile experience are table stakes.
5. **Learn from 4for4 and PlayerProfiler:** participation, touch/target, matchup and advanced player data can improve signal quality, but each feature must earn its weight through out-of-sample testing.
6. **Treat Yahoo as both integration partner and benchmark.** Its built-in projection partners, ceiling/floor, customizable projections and Assistant GM mean D.N.A. must demonstrate a measurable improvement over the user's existing platform.
7. **Treat Sleeper and ESPN as UX benchmarks.** A powerful model with poor mobile execution will not compete effectively.

## Source register

All sources below were reviewed on 2026-12-17. Product claims can change; re-check before relying on them in public marketing or pricing comparisons.

- FantasyPros tools: https://www.fantasypros.com/fantasy-football-tools/
- FantasyPros MyPlaybook: https://www.fantasypros.com/nfl/myplaybook/intro.php
- FantasyPros MCP tool list: https://www.fantasypros.com/mcp/
- FantasyPros MCP support documentation: https://support.fantasypros.com/hc/en-us/articles/55238312588571-What-tools-are-available-in-the-FantasyPros-MCP-Server
- RotoWire projections: https://www.rotowire.com/football/projections.php
- Yahoo player projections: https://help.yahoo.com/kb/SLN37135.html
- Sleeper fantasy football: https://sleeper.com/fantasy-football
- Sleeper waiver settings: https://support.sleeper.com/en/articles/1876041-what-types-of-waivers-do-you-support
- ESPN Fantasy app and alerts: https://support.espn.com/hc/en-us/articles/47079289156628-ESPN-Fantasy-App-and-Alerts
- ESPN Fantasy app redesign: https://espnpressroom.com/press-release/espn-fantasy-football-30th-anniversary-new-design-new-features-all-new-fantasy-app-for-2025/
- 4for4 tools: https://www.4for4.com/fantasy-football-tools
- 4for4 membership features: https://www.4for4.com/why-join-4for4-fantasy-football
- PlayerProfiler rankings: https://www.playerprofiler.com/fantasy-football-rankings/

## Next benchmark work

- Build matched weekly tests against FantasyPros, Yahoo and RotoWire projections using the same scoring, player pool and cutoff.
- Add 4for4 usage/participation signals and PlayerProfiler matchup metrics as optional comparison features only when lawful access and provenance are available.
- Compare mobile workflow and notification quality against ESPN and Sleeper.
- Report D.N.A. vs consensus projection error, ranking accuracy, start/sit regret, waiver value and win-probability calibration with sample sizes and uncertainty intervals.
- Revisit this snapshot monthly during season and before/after each season.

No superiority claim is authorized by this baseline.