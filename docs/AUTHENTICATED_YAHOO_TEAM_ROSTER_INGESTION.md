# Authenticated Yahoo complete-team roster ingestion

## Entry point
`app.services.yahoo_team_rosters.ingest_authenticated_yahoo_team_rosters`

This is the trusted ingestion path for complete team roster snapshots used by matchup decisions. It is separate from the Flaim bridge and from the generic parsed/unverified team roster importer.

## Required inputs
- The persisted `LeagueProfileRow` for the exact Yahoo owner, provider user, league, season and authenticated team.
- `authenticated_owner_id` and `authenticated_provider_user_id` derived from the authenticated request and OAuth token record, not request-body values.
- A profile with `verification_state=verified` and `_dna.verification_source=authenticated_yahoo_oauth_import`, exact provider user ID, league key and own team key.
- A complete Yahoo team directory whose team count matches verified league settings and includes the authenticated team.
- Fetch callbacks bound to that tenant's Yahoo OAuth token. They must retrieve every team roster from the same league.
- An exact player-ID parser backed by the canonical player crosswalk.

## Validation and persistence
- Fetch and parse every team roster before the first database write.
- Require exact team keys, complete team count, unique provider and canonical player IDs across all team rosters, and nonempty provider eligibility for every player.
- Mark eligibility verified only after the OAuth-bound fetch, exact provider identity and canonical crosswalk checks have passed.
- Persist the user's own roster into `LeagueRosterPlayerRow` for existing lineup eligibility checks.
- Persist every team's roster as append-only `YahooTeamRosterSnapshotRow` plus child `YahooTeamRosterPlayerRow` records with `completeness_state=authenticated_verified`.
- The caller owns the transaction and must roll back if any later persistence step fails. This function never commits a partial league snapshot.

## Consumer contract
`orchestrate_matchup_win_forecast` requires fresh snapshots for both the user's team and opponent, exact owner/provider/league/season/week/team IDs, matching retrieval timestamps, complete child rows and verified eligibility. It reconciles the caller's League Truth player IDs and opponent eligibility map against those persisted records. Imported-unverified Flaim snapshots and generic `provider_response_parsed` Yahoo snapshots cannot pass this gate.

## Security boundary
The fetch callbacks must be created by the OAuth service after validating the tenant-bound Yahoo token and provider user ID. This service binds the resulting data to that authenticated identity and verified league profile; it does not itself perform OAuth or make HTTP calls. Do not expose this function directly as a public request-body endpoint.
