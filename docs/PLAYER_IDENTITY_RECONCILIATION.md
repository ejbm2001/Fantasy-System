# Authoritative NFL Player Identity Reconciliation

## Canonical identity

D.N.A. uses the exact NFL GSIS identifier as its canonical player identity
(`gsis:<gsis_id>`). Player names are display metadata only and must never be
used to create a provider crosswalk.

## Catalog sources

1. nflverse `players.csv` supplies GSIS-keyed player metadata.
2. DynastyProcess/ffverse `db_playerids.csv` supplies external player IDs keyed
   by GSIS, including Yahoo, ESPN, Sleeper, and SportRadar identifiers.
3. Each import is idempotent. Existing mappings cannot be reassigned. Rows
   without GSIS IDs are ignored. GSIS-linked placeholder or historical rows
   without a usable name or position are skipped rather than aborting the
   catalog sync. A missing display name may be reconstructed from source
   first/last-name fields; a usable position remains mandatory.
4. If a provider ID is attached to multiple GSIS identities inside the source
   bridge, that provider ID is quarantined and none of its conflicting mappings
   are imported. The sync reports the ambiguous-ID count. Conflicts with an
   already persisted mapping still fail closed and abort the transaction.

The catalogs are intentionally separate. Yahoo IDs are not assumed to exist in
nflverse `players.csv`; they are imported from the fantasy ID bridge.

## SportsDataIO mapping

SportsDataIO's numeric `PlayerID` is a distinct provider identifier. It is not
assumed to equal `fantasy_data_id` or `sportradar_id`. The ingestion adapter
uses the documented `SportRadarPlayerID` cross-reference from SportsDataIO
Player Details and joins that exact UUID to the `sportradar_id` crosswalk.
Only then does it register the numeric SportsDataIO `PlayerID` to the same
GSIS canonical player. Missing or conflicting cross-references remain unmapped.

## Staging operation

After database migrations, run:

```bash
python scripts/sync_nflverse_player_directory.py
```

The command fetches both complete catalogs before opening one database
transaction, imports canonical player records and crosswalks, and prints counts.
Run it only against the intended staging database first.

## Required verification

- Unit tests cover exact-ID parsing, leading-zero preservation, duplicate GSIS
  records, idempotency, conflicting identities, crosswalk remapping, and the
  SportsDataIO-to-SportRadar-to-GSIS bridge.
- Re-run the read-only nflverse weekly results preview after staging sync.
- Require mapped player coverage and zero unexpected identity conflicts before
  permitting outcome scoring. Unmapped players remain blocked.
- Do not infer a SportsDataIO ID from a name, team, position, FantasyData ID,
  or other similarly named field.
