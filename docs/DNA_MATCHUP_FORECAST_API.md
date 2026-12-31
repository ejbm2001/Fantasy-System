# D.N.A. Authenticated Yahoo Matchup Forecast API

**Roster snapshot route:** `POST /v1/leagues/yahoo/{league_id}/team-rosters/sync`

**Forecast route:** `POST /v1/dna/leagues/yahoo/{league_id}/matchups/forecast`

## Authenticated roster snapshot prerequisite

The roster sync route resolves the tenant-bound Yahoo OAuth token and exact verified league/team profile, fetches the full team directory and every team roster before writing, verifies team keys, canonical player crosswalks, unique league-wide player membership, and provider-reported eligible positions. It writes append-only team snapshots marked `authenticated_verified` and updates the current owned-roster table used by start/sit eligibility checks.

This verifies roster membership and eligible positions only. It does not infer the active lineup, player game status, or a matchup forecast.

## League Truth claim requirements

The forecast route requires fresh authenticated own-team and opponent-team snapshots for the exact league, season and week, with one common retrieval timestamp. It derives opponent ID and timing from a registered schedule claim; neither can be supplied authoritatively by the caller.

- Schedule claim: `subject_type=league_matchup`, `subject_id={league_id}:{team_id}:{season}:w{week}`, `claim_type=matchup_schedule`, `evidence_class=verified_fact`. Its metadata must include exact league/team/season/week, opponent team ID, `lineup_lock_at`, and `event_cutoff_at`.
- Player status claim: `subject_type=player`, canonical player ID as subject, `claim_type=player_status`, `evidence_class=verified_fact`, and normalized `metadata_json.status`. Every player in either submitted lineup needs a fresh status claim. Same-time conflicting claims block the forecast.
- Joint environment claim: `subject_type=league_matchup`, same matchup subject ID, `claim_type=joint_scenario_distribution`, `evidence_class=projection`. Metadata must match model version, confidence, environment probability, and the SHA-256 digest of each supplied distribution.

The source-claim verifier checks `distribution_sha256` for independent per-player outcome samples and `joint_distribution_sha256` for empirical joint outcome rows. Joint-row hashes cover the exact ordered rows and all player IDs/outcomes. The generator accepts negative fantasy point outcomes. All source claims must resolve to enabled registry entries and satisfy freshness and exact scope checks.

## Request behavior

The request contains season/week, forecast key, event-definition version/description, and a full joint scenario generation request. The server overwrites forecast issue time with its own request timestamp, verifies the persisted Yahoo scoring hash and active roster-slot configuration, builds the League Truth snapshot, verifies all source claims, generates joint scenarios, and passes them through the central matchup orchestrator. The response includes the matchup forecast, scenario generation limitations, and source-claim verification references. The forecast is immutable and pregame. Reusing a forecast key or encountering incomplete/ambiguous evidence fails closed.

## Statistical and operational limits

- Empirical joint rows preserve only the dependence encoded by the upstream model or samples; they do not estimate missing covariance.
- The compatibility fallback uses shared environment regimes but assumes conditional independence of player residual outcomes within each regime.
- Forecast frequencies remain uncalibrated until adequate chronological and independent holdout evidence is available.
- Binary calibration reports aggregate and chronological holdout Brier/log-loss and Wilson reliability intervals, but do not adjust model probabilities.
- Both routes are read-only with respect to Yahoo roster transactions and lineup changes.
- Live verification requires approved Yahoo application access and an authorized connected account, plus real registered schedule, player-status, and model-distribution claims.
