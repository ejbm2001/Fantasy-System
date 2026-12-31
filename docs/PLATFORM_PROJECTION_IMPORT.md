# Fantasy platform projection import

D.N.A. benchmarks only platform projections that are captured with trustworthy source times and can be matched to the same canonical player and league scoring rules.

## CSV columns

Required header:

```csv
platform_name,source_record_id,player_id,position,projected_points,scoring_format,league_configuration_hash,observed_at,retrieved_at
```

Example row (illustrative only):

```csv
Yahoo,yahoo-projection-123,provider-player-crosswalk-001,RB,17.4,ppr,<64-character-verified-league-hash>,2026-12-01T10:00:00Z,2026-12-01T10:01:00Z
```

- `player_id` must be D.N.A.'s canonical player ID, not an unverified name match or provider-specific ID.
- `scoring_format` is one of `ppr`, `half_ppr`, `non_ppr`, or `custom`.
- `league_configuration_hash` must match the verified league settings snapshot.
- Timestamps must include UTC offset / timezone. Both must be no later than D.N.A.'s forecast issue time.
- Each import batch must contain one row per player; duplicates are rejected.
- Preserve the original platform export/source record identifier and source observation time.

## Provider status

| Platform | League context | Documented individual weekly projections |
|---|---|---|
| Yahoo | Authorized OAuth API | Not assumed available from the documented player-stats resource; verify current entitlement and response before enabling |
| ESPN | No supported public projection adapter | Not verified |
| Sleeper | Public league API | Not documented as a player-projection feed |
| Other | Adapter by reviewed authorization | Pending |

Do not scrape authenticated pages, reuse browser cookies, or depend on undocumented endpoints. If a platform cannot supply a documented projection feed, use a lawful export or licensed projection source and label its provenance accurately.

## Evaluation

D.N.A. and the platform are scored against the same final player outcome. Reports are separated by platform, scoring format, position, season and week. No projection is inferred where a baseline is missing. Point-projection MAE/RMSE is not a measure of lineup-decision value or matchup win probability.
