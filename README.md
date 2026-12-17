# Fantasy-System
Fantasy football

## D.N.A. development

The initial evidence-first recommendation explanation engine is in `dna/intelligence.py`.
See [the comprehensive football intelligence specification](docs/DNA_COMPREHENSIVE_FOOTBALL_INTELLIGENCE.md)
for required evidence, waiver-wire review, safety rules, and acceptance criteria. See also
[the injury, usage, game-script, and divisional intelligence specification](docs/INJURY_USAGE_GAME_SCRIPT_DIVISIONAL_INTELLIGENCE.md),
[the Player-to-Team Cascade Engine specification](docs/PLAYER_TO_TEAM_CASCADE_ENGINE.md),
[the Live Football Event Intelligence specification](docs/LIVE_FOOTBALL_EVENT_INTELLIGENCE.md), and
[the Provider Integration & Source Reliability specification](docs/PROVIDER_INTEGRATION_SOURCE_RELIABILITY.md), and
[the Prediction Ledger & Calibration specification](docs/PREDICTION_LEDGER_CALIBRATION.md), and
[the Historical Football Data Warehouse specification](docs/HISTORICAL_FOOTBALL_DATA_WAREHOUSE.md).

Run the unit tests with:

```bash
python -m unittest discover -s tests -v
```

This remains an evidence-processing foundation, not a live data integration. NFL,
weather, fantasy-provider, standings, and waiver feeds must be connected, authorized,
and tested before the system can claim current or autonomous monitoring.


Prediction calibration records are append-only; metrics are computed from verified sourced outcomes. See docs/PREDICTION_LEDGER_CALIBRATION.md.

Calibration integration tests include immutable forecast IDs and decision-report embedding.

The append-only SQLite warehouse persists sourced historical facts and immutable prediction records; live feed adapters remain separate work.

NFL player-game ingestion contracts and the host-driven polling scheduler are documented in [NFL Player-Game Statistics Ingestion](docs/NFL_PLAYER_GAME_INGESTION.md).

NFL injury, transaction, depth-chart, team-assignment and coaching event ingestion contracts are documented in [NFL Football Event Ingestion](docs/NFL_FOOTBALL_EVENT_INGESTION.md).

The Player Opportunity and Injury Domino Engine links explicit out-status injuries to same-team depth-chart promotions and summarizes historical usage; it does not infer unverified replacements or future fantasy points.

The [Opponent Counter-Adjustment Engine](docs/OPPONENT_COUNTER_ADJUSTMENT_ENGINE.md) traces sourced defensive adjustments to observed offensive countermeasures. It does not assume how defenses will react or invent counter responses.


## Predictive Defensive Vulnerability Intelligence

The evidence-gated engine separates repeated historical defensive weaknesses, documented offensive exploitation, and verified compatibility with an upcoming opponent. Findings require a configurable minimum of distinct verified games (default 3), verified exploitation evidence, and verified upcoming matchup compatibility. Projected or assumed evidence cannot satisfy readiness. The engine preserves defender identity, situation, metric/baseline, sample size, source timestamps, confidence and caveats. It does not fetch live film/charting feeds or invent fantasy-point adjustments; incomplete assessments block recommendation readiness.


## Weekly Top-5 Priority Adds

Permanent requirements for Tuesday position-by-position, league-isolated waiver priority reports with evidence-gated D.N.A. projections and daily material-change monitoring are documented in [docs/WEEKLY_TOP5_PRIORITY_ADDS.md](docs/WEEKLY_TOP5_PRIORITY_ADDS.md). Scheduled monitoring is active, but live full-pool feeds and validated weekly D.N.A. projections remain implementation dependencies.


The [Weekly Top-5 Waiver Priority Engine](docs/WEEKLY_TOP5_PRIORITY_ADDS.md) ranks confirmed available players per league and position, and only displays fantasy-point estimates from validated player-, league- and scoring-specific D.N.A. projections. Its provider and projection dependencies remain explicit.


## Opponent Transaction Intelligence

D.N.A. tracks league-wide opponent adds, drops, waiver activity and trades, with cautious roster-focus hypotheses and current-availability checks before surfacing dropped-player opportunities. It is integrated into the decision report and fails closed on incomplete transaction evidence. Provider adapters, persistent polling cursors and automated alerts remain integration work; see [Opponent Transaction Intelligence](docs/OPPONENT_TRANSACTION_INTELLIGENCE.md).


## Strategic Blocking & Game-Theory Roster Management

D.N.A. evaluates unconventional opponent-aware adds, including blocking a likely opponent acquisition, only when league rules, roster space and availability are verified and the expected benefit outweighs roster, waiver and alternative costs. Speculative opponent intent triggers monitoring rather than an aggressive move. See [the strategic blocking specification](docs/STRATEGIC_BLOCKING_GAME_THEORY.md).


## Connected League Snapshot Bridge

`dna/flaim_snapshot_adapter.py` normalizes authorized Flaim transaction and all-team roster snapshots into league-scoped D.N.A. opponent-transaction records. It confirms a dropped player is available only when the provider's all-team roster snapshot is explicitly complete; truncated transaction windows remain incomplete. The adapter is pure and does not itself authenticate, fetch, schedule or persist Flaim data. See [Opponent Transaction Intelligence](docs/OPPONENT_TRANSACTION_INTELLIGENCE.md).

The strategic blocking decision engine is implemented in `dna/strategic_roster_decision.py` and is integrated into the decision report. It compares direct player value and probability-weighted opponent denial value against roster, waiver and alternative costs, with verified-evidence gates for blocking-only moves.


## Current and Upcoming Matchup Planning

Every D.N.A. decision report carries a current/upcoming matchup planning horizon. The engine requires sourced, timestamped matchup evidence, surfaces preparation actions, and flags missing matchup evidence rather than presenting unsupported plans. The planning framework considers the current matchup, next matchup, remaining schedule and playoff horizon; actual plan content must be supplied by connected league/schedule and football-data integrations.
