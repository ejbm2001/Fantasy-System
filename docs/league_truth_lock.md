# League Truth Lock

## Purpose

The League Truth Lock is a fail-closed precondition for consequential fantasy decisions. It does not project players, choose lineups, or contact providers. Its only output is whether the supplied league context is sufficiently complete and trustworthy to proceed.

## Required evidence

Every decision must supply one and only one claim for each required field:

- `league_identity`
- `team_identity`
- `scoring_settings`
- `roster`
- `opponent`
- `availability`

Each claim must be marked `verified`, contain a usable value and source, carry a timezone-aware retrieval timestamp, and match the requested league ID, team ID, and season.

## Default freshness limits

| Evidence | Maximum age |
|---|---:|
| League identity | 24 hours |
| Team identity | 24 hours |
| Scoring settings | 24 hours |
| Roster | 30 minutes |
| Opponent | 30 minutes |
| Player availability | 15 minutes |

Callers may tighten or explicitly configure these limits. A future timestamp, duplicate claim, wrong league/team/season, empty value, missing source, non-verified state, or stale claim blocks the gate.

## Integration contract

Call `evaluate_league_truth(request, evidence)` immediately before any start/sit, add/drop, waiver, trade, playoff, or matchup recommendation. If `may_make_consequential_decision` is false, the caller must not emit the recommendation as actionable. The returned blocked reasons and source timestamps should be exposed in the decision audit.

The caller remains responsible for retrieving provider evidence, proving user/account ownership, checking that the roster and opponent belong to the same league, and mapping provider payloads into canonical values. This module does not itself authenticate a user or guarantee that a provider's claim is truthful.

## Current limitations

- Implemented as a provider-agnostic pure gate with unit tests.
- Not yet wired into `app/main.py` or any route because the tracked application core/database/schema/service modules are missing.
- Does not yet verify provider signatures, crosswalk player identities, or transaction atomicity.
- Does not authorize a user to access a league; tenant authorization must run before this gate.
- Passing the gate is necessary, not sufficient: downstream decision engines must still enforce player-specific evidence, lineup eligibility, and decision safety.

## Verification

The isolated GitHub Actions workflow runs both `tests/test_league_truth_lock.py` and `tests/test_supporting_cast_impact.py`. A green result validates these pure modules only; it does not validate application startup, Yahoo access, or end-to-end recommendations.
