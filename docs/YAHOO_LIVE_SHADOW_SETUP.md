# Yahoo live schedule shadow check

The Yahoo schedule client is read-only. It does not change lineups, rosters,
waivers, trades, or league settings.

## Runtime inputs

Supply these environment variables from a protected secret manager or a local
shell session. Never commit them, print the access token, or paste credentials
into chat:

- `YAHOO_ACCESS_TOKEN`: current Yahoo Fantasy API OAuth bearer token.
- `YAHOO_LEAGUE_KEY`: exact Yahoo league key, e.g. `470.l.131831`.
- `YAHOO_TEAM_IDS`: comma-separated numeric team IDs for every league team.
- `YAHOO_WEEKS`: comma-separated schedule weeks to retrieve.

Example (use your own protected token injection, not a literal token in shell
history):

```sh
python scripts/fetch_yahoo_schedule.py
```

For the two configured leagues, run separate invocations with their own league
key and complete team-ID list. Never combine team keys from different leagues.
The script emits normalized schedule rows only after every requested team has a
matching response and at least one valid matchup in the requested week set.
Missing responses, empty team schedules, malformed XML, and conflicting rows
cause a nonzero exit rather than being interpreted as byes.

## Current integration boundary

The repository includes the OAuth bearer-token HTTP client and one-shot runner,
but a live request still requires a valid token injected into the runtime.
Flaim's connected Yahoo tools currently expose league-level matchup retrieval,
not the raw team-level OAuth endpoint. No credentials are stored in the repo.
