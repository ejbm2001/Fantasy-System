# Yahoo live schedule shadow check

The Yahoo schedule client is read-only. It does not change lineups, rosters,
waivers, trades, or league settings.

## Confirmed league/team keys

Current complete Yahoo roster reads confirmed all 12 team IDs in each league.
The leagues must always be retrieved separately:

| League | Yahoo league key | Team IDs |
|---|---|---|
| Return of the Masters | `470.l.131831` | `1,2,3,4,5,6,7,8,9,10,11,12` |
| House of Pain | `470.l.1308208` | `1,2,3,4,5,6,7,8,9,10,11,12` |

## Runtime inputs

Supply these environment variables from a protected secret manager or a local
shell session. Never commit them, print the access token, or paste credentials
into chat:

- `YAHOO_ACCESS_TOKEN`: current Yahoo Fantasy API OAuth bearer token.
- `YAHOO_LEAGUE_KEY`: exact Yahoo league key.
- `YAHOO_TEAM_IDS`: comma-separated numeric team IDs for every league team.
- `YAHOO_WEEKS`: comma-separated schedule weeks to retrieve.

The GitHub Actions workflow has an optional live schedule step. If the protected
repository secret `YAHOO_ACCESS_TOKEN` is available, CI checks weeks 15, 16,
and 17 in both leagues independently. If the secret is absent, that step safely
reports a skip; the unit tests and public injury-feed smoke check still run.

Example local invocation (inject the token from a secure store; do not put a
literal token in shell history):

```sh
YAHOO_LEAGUE_KEY=470.l.131831 \
YAHOO_TEAM_IDS=1,2,3,4,5,6,7,8,9,10,11,12 \
YAHOO_WEEKS=15,16,17 \
python scripts/fetch_yahoo_schedule.py
```

Run the same command with league key `470.l.1308208` for House of Pain.
Never combine team keys from different leagues. The script emits normalized
schedule rows only after every requested team has a matching response and at
least one valid matchup in the requested week set. Missing responses, empty
team schedules, malformed XML, and conflicting rows cause a nonzero exit
rather than being interpreted as byes.

## Current integration boundary

The repository includes the OAuth bearer-token HTTP client, parser, and
one-shot runner. The repository runtime does not have access to the Yahoo
OAuth token held by Flaim's separate connector, so the direct authenticated
endpoint remains unverified unless the protected CI secret is configured.
No credentials are stored in the repo.
