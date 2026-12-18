# D.N.A. Initial Yahoo League Setup

This setup intentionally targets only the user's two existing Yahoo NFL leagues.

| League | Yahoo league key | Expected team | Season |
|---|---|---|---:|
| Return of the Masters | `470.l.131831` | BRUNO BOYS (team 8) | 2026 |
| House of Pain | `470.l.1308208` | Orange Crush (team 2) | 2026 |

## Import boundary

The Yahoo import endpoint defaults to Yahoo NFL game key `470`. It discovers the authenticated Yahoo account's leagues and owned teams, but imports only the two configured league IDs above. Both must be returned by Yahoo, and each league's exact key, name, season, and owned team ID must match the allowlist. An absent or mismatched target fails the import closed; unrelated leagues are ignored.

The allowlist is implemented in `app/services/yahoo_league_targets.py` and covered by focused tests. It is an initial 2026 setup, not a claim that Yahoo has authenticated or verified the live league settings.

## Connection prerequisites

Before the live import can run, configure the Yahoo developer application's client ID, client secret, HTTPS redirect URI, and OAuth token encryption key in the local environment or approved secret store. Yahoo consent must be completed by the account owner. The OAuth flow requests read-only Fantasy Sports access (`fspt-r`) and OpenID identity.

Use the local API's `GET /v1/oauth/yahoo/authorize` route to begin consent, then `POST /v1/yahoo/leagues/import` after the callback completes. The endpoint performs read-only discovery/settings retrieval. It does not modify lineups, add/drop players, or make league transactions.

## League truth status

- Return of the Masters: known team identity and previously supplied settings are available as setup context; live Yahoo settings must still be fetched and validated before the profile is considered authoritative.
- House of Pain: team identity is known, but its settings are incomplete in the current setup context; Yahoo must supply the complete scoring, roster, and playoff configuration.
- Roster/player records must resolve through exact Yahoo player-ID crosswalks. Missing mappings remain blocked; no name-based identity matching is permitted.
- The two league profiles remain tenant-scoped and separate. Do not reuse settings, rosters, transactions, or waiver pools across league IDs.

## Safe first test

1. Complete Yahoo OAuth with the read-only scope.
2. Import the two configured leagues.
3. Confirm both profiles report the correct league ID, name, season, and owned team ID.
4. Confirm full roster positions, scoring categories, team count, and playoff settings are present.
5. Fetch each league's roster independently and reconcile all player IDs.
6. Keep every operation read-only until both league truth profiles and roster snapshots pass validation.

A successful OAuth connection alone is not proof of league readiness. A partial profile or unresolved player identity must block recommendations that depend on it.
