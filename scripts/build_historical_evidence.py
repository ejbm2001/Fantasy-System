"""Acquire and audit timestamped historical context sources for the 2016-2026 replay.

The output is an evidence/coverage audit, not permission to use every source as a
pregame feature. Only records with defensible as-of semantics are marked
point-in-time eligible. Postgame observations and date-only events remain
restricted to lagged or explanatory use.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
from datetime import UTC, date, datetime
from pathlib import Path
from urllib.request import Request, urlopen

import pyarrow.parquet as pq

BASE = "https://github.com/nflverse/nflverse-data/releases/download"
USER_AGENT = "DNA-Historical-Evidence-Audit/0.1"


def fetch(url: str) -> bytes:
    request = Request(url, headers={"User-Agent": USER_AGENT, "Accept": "*/*"})
    with urlopen(request, timeout=120) as response:
        if response.status != 200:
            raise RuntimeError(f"HTTP {response.status} downloading {url}")
        return response.read()


def parse_datetime(value: object) -> datetime | None:
    if value is None or not str(value).strip():
        return None
    raw = str(value).strip().replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(raw)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(UTC)


def parse_date(value: object) -> date | None:
    if value is None or not str(value).strip():
        return None
    raw = str(value).strip()
    try:
        return date.fromisoformat(raw[:10])
    except ValueError:
        return None


def injuries_as_of(rows: list[dict], season: int, week: int, cutoff: datetime) -> list[dict]:
    eligible = []
    for row in rows:
        if int(row.get("season") or 0) != season or int(row.get("week") or 0) != week:
            continue
        observed = parse_datetime(row.get("date_modified"))
        if observed is not None and observed <= cutoff:
            eligible.append(row)
    return eligible


def depth_chart_as_of(rows: list[dict], cutoff: datetime) -> list[dict]:
    eligible = []
    for row in rows:
        observed = parse_datetime(row.get("dt"))
        if observed is not None and observed <= cutoff:
            eligible.append(row)
    if not eligible:
        return []
    latest_by_team: dict[str, datetime] = {}
    minimum = datetime.min.replace(tzinfo=UTC)
    for row in eligible:
        team = str(row.get("team") or "").upper()
        observed = parse_datetime(row.get("dt"))
        if team and observed and observed > latest_by_team.get(team, minimum):
            latest_by_team[team] = observed
    return [
        row for row in eligible
        if str(row.get("team") or "").upper() in latest_by_team
        and parse_datetime(row.get("dt")) == latest_by_team[str(row.get("team") or "").upper()]
    ]


def depth_chart_week_proxy(rows: list[dict], season: int, week: int) -> list[dict]:
    """Return legacy week-labelled depth rows without claiming timestamp precision."""
    return [
        row for row in rows
        if int(row.get("season") or 0) == season
        and int(row.get("week") or 0) == week
        and str(row.get("game_type") or "").upper() == "REG"
    ]


def transactions_before_cutoff(rows: list[dict], cutoff: datetime) -> list[dict]:
    # Transaction source has date precision, not a reliable time of day.
    # Exclude same-day records to avoid assuming an event preceded the forecast.
    return [
        row for row in rows
        if (event_date := parse_date(row.get("date"))) is not None
        and event_date < cutoff.date()
    ]


def read_parquet(payload: bytes, label: str) -> tuple[list[dict], list[str]]:
    try:
        table = pq.read_table(io.BytesIO(payload))
    except Exception as exc:
        raise RuntimeError(f"invalid Parquet source {label}") from exc
    return table.to_pylist(), list(table.column_names)


def source_url(kind: str, season: int) -> str:
    return f"{BASE}/{kind}/{kind}_{season}.parquet"


def acquire_source(kind: str, season: int) -> tuple[list[dict], dict]:
    url = source_url(kind, season)
    payload = fetch(url)
    rows, columns = read_parquet(payload, f"{kind}_{season}")
    return rows, {
        "url": url,
        "sha256": hashlib.sha256(payload).hexdigest(),
        "bytes": len(payload),
        "row_count": len(rows),
        "columns": columns,
    }


def build_audit(backtest_input: dict) -> dict:
    seasons_report = []
    source_manifest = {}
    for season_payload in sorted(backtest_input["seasons"], key=lambda item: int(item["season"])):
        season = int(season_payload["season"])
        weeks = sorted(season_payload["weeks"], key=lambda item: int(item["week"]))
        source_rows: dict[str, list[dict]] = {}
        for kind in ("injuries", "depth_charts", "transactions", "snap_counts"):
            rows, meta = acquire_source(kind, season)
            source_rows[kind] = rows
            source_manifest[f"{kind}_{season}"] = meta

        prior_participation = []
        prior_season = season - 1
        if prior_season >= 2016:
            prior_participation, meta = acquire_source("pbp_participation", prior_season)
            source_manifest[f"pbp_participation_{prior_season}_prior_only"] = meta

        weekly = []
        for week_payload in weeks:
            week = int(week_payload["week"])
            cutoff = parse_datetime(week_payload["issued_at"])
            if cutoff is None:
                raise RuntimeError(f"{season} week {week}: invalid issued_at timestamp")
            injury_rows = injuries_as_of(source_rows["injuries"], season, week, cutoff)
            depth_has_timestamp = "dt" in source_manifest[f"depth_charts_{season}"]["columns"]
            depth_rows = (
                depth_chart_as_of(source_rows["depth_charts"], cutoff)
                if depth_has_timestamp else []
            )
            depth_week_proxy = (
                [] if depth_has_timestamp else
                depth_chart_week_proxy(source_rows["depth_charts"], season, week)
            )
            transaction_rows = transactions_before_cutoff(source_rows["transactions"], cutoff)
            snap_rows = [
                row for row in source_rows["snap_counts"]
                if int(row.get("season") or season) == season
                and int(row.get("week") or 0) < week
            ]
            injury_has_timestamp = "date_modified" in source_manifest[f"injuries_{season}"]["columns"]
            game_context = week_payload.get("game_context", [])
            weekly.append({
                "week": week,
                "forecast_cutoff": cutoff.isoformat(),
                "schedule_market_weather_context": {
                    "games": len(game_context),
                    "games_with_closing_total": sum(
                        row.get("closing_total_line") is not None for row in game_context
                    ),
                    "games_with_closing_spread": sum(
                        row.get("closing_spread_line") is not None for row in game_context
                    ),
                    "games_with_observed_temperature": sum(
                        row.get("temperature_f") is not None for row in game_context
                    ),
                    "games_with_observed_wind": sum(
                        row.get("wind_mph") is not None for row in game_context
                    ),
                    "policy": "closing market lines and game-time weather are audit/benchmark context only; not pre-cutoff forecast features",
                },
                "injury_reports": {
                    "eligible_rows": len(injury_rows),
                    "status": (
                        "point_in_time_eligible"
                        if injury_has_timestamp else "excluded_missing_observation_timestamp"
                    ),
                    "rule": "date_modified <= forecast_cutoff",
                },
                "depth_charts": {
                    "eligible_rows": len(depth_rows),
                    "latest_snapshot_teams": len({
                        str(row.get("team") or "").upper() for row in depth_rows
                    }),
                    "week_labeled_proxy_rows": len(depth_week_proxy),
                    "status": (
                        "timestamped_snapshot_as_of_cutoff"
                        if depth_has_timestamp and depth_rows
                        else "week_labeled_proxy_no_publication_timestamp"
                        if depth_week_proxy
                        else "no_prior_snapshot"
                    ),
                    "rule": (
                        "latest per-team dt <= forecast_cutoff"
                        if depth_has_timestamp
                        else "season + week + game_type=REG; no publication timestamp, proxy only"
                    ),
                },
                "transactions": {
                    "eligible_rows": len(transaction_rows),
                    "status": "date_only_strictly_before_forecast_day",
                    "rule": "date < forecast_cutoff calendar date; same-day excluded",
                    "limitation": "source omits some transaction classes and cannot rebuild exact rosters",
                },
                "snap_counts": {
                    "prior_week_rows": len(snap_rows),
                    "status": "lagged_proxy_not_strict_point_in_time",
                    "rule": "target week excluded; publication timestamp unavailable",
                },
                "participation_prior_season": {
                    "season": prior_season if prior_participation else None,
                    "rows": len(prior_participation),
                    "status": (
                        "prior_season_only_postseason_release"
                        if prior_participation else "unavailable_prior_season"
                    ),
                    "rule": "never use target-season participation in that season's forecasts",
                },
            })
        seasons_report.append({
            "season": season,
            "source_rows": {
                kind: len(rows) for kind, rows in source_rows.items()
            },
            "weekly_evidence": weekly,
        })

    return {
        "status": "historical_context_sources_acquired_and_audited",
        "scope": "2016-2025 completed seasons plus completed 2026 weeks in the supplied backtest input",
        "source_manifest": source_manifest,
        "seasons": seasons_report,
        "external_source_catalog": [
            {
                "source": "NOAA NCEP GFS 0.25-degree historical forecast archive (UCAR dataset d084001)",
                "coverage": "2015-01-15 through 2027-01-14 in the published archive; forecast cycles 00/06/12/18 UTC with 3-hourly lead times through 240 hours",
                "use": "reconstruct stadium weather forecasts by selecting an initialization time <= forecast cutoff and interpolating forecast lead-time fields at stadium coordinates",
                "status": "identified; GRIB2 extraction, stadium-coordinate validation and point-in-time tests not yet automated",
            },
            {
                "source": "NOAA/NCEI National Digital Forecast Database (NDFD)",
                "coverage": "historical forecast products from 2004; online archive availability varies by product and is described as approximately ten years",
                "use": "candidate independent point-forecast weather source when original issue time and valid time can be retained",
                "status": "identified; product-specific archive completeness and extraction not yet verified",
            },
            {
                "source": "NOAA/NCEI and historical stadium weather observation archives",
                "use": "observed game-time conditions for postgame explanatory analysis only",
                "not_allowed": "observed game-time weather is not a pregame forecast",
                "status": "not downloaded pending source-specific license and provenance review",
            },
            {
                "source": "SportsDataIO historical Vault",
                "coverage": "10+ years of NFL data, subject to licensed coverage",
                "use": "independent outcome/statistics cross-check only",
                "not_allowed": "provider states historical archive stores final revisions, not point-in-time revision trails; injury feed is game-start status and depth charts are current-state only",
                "status": "commercial access; not a solution for historical pregame injury/depth snapshots",
            },
            {
                "source": "Sportradar NFL Weekly Injuries",
                "coverage": "season/week endpoint; access level and historical availability depend on contract",
                "use": "candidate official injury-report corroboration when source timestamps and historical archive rights are confirmed",
                "status": "commercial access; no historical snapshot/revision guarantees verified",
            },
            {
                "source": "The Odds API historical NFL snapshots",
                "coverage": "featured markets from 2020-06-06; 10-minute snapshots, then 5-minute from 2022-09",
                "use": "pregame market context only when snapshot and bookmaker last_update are <= forecast cutoff",
                "status": "requires paid API key; not silently substituted with closing lines",
            },
            {
                "source": "EndzoneAPI historical NFL closing lines",
                "coverage": "closing spread and total since 1999; moneyline since 2010",
                "use": "market benchmark only unless source provides a verified pre-cutoff timestamp",
                "status": "publicly documented; optional API key; closing values are not pregame snapshots",
            },
            {
                "source": "FantasyPros expert consensus rankings via DynastyProcess",
                "coverage": "archived scrape dates since 2019-12-27",
                "use": "external ranking benchmark only when scrape_date <= forecast cutoff",
                "status": "requires license/redistribution review before incorporation",
            },
            {
                "source": "NFL official Game Books",
                "use": "independent postgame box-score/stat correction audit",
                "status": "official per-game PDFs; bulk archival extraction not yet automated",
            },
        ],
        "policy": {
            "missing_or_untimestamped_evidence": "unknown; never impute healthy, inactive, available or zero",
            "postgame_features": "lagged only after their publication/finality gate; never same-week pregame inputs",
            "source_licensing": "nflverse CC-BY-4.0 datasets may be used with attribution; FTN participation data is CC-BY-SA-4.0",
            "promotion": "no new feature/model promoted without position-specific walk-forward improvement and no material subgroup regression",
        },
        "limitations": [
            "Injury date_modified is absent from 2025 onward; those reports are retained as unverified context and excluded from point-in-time forecasts.",
            "Depth-chart dt is a source-load timestamp and is filtered to snapshots no later than each forecast cutoff.",
            "Transactions have date-only precision and incomplete transaction classes; same-day events are excluded and transactions do not rebuild rosters.",
            "Snap counts are postgame and lack per-record publication timestamps; they are audit/lagged proxy data, not strict same-week pregame evidence.",
            "Participation data is available only after the season/postseason release and is prior-season-only.",
            "Weather observations during a game cannot be used as pregame forecast features.",
            "Closing betting lines cannot be used as earlier pregame snapshots.",
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    payload = json.loads(args.input.read_text(encoding="utf-8"))
    audit = build_audit(payload)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(audit, indent=2), encoding="utf-8")
    print(json.dumps({
        "status": audit["status"],
        "source_files": len(audit["source_manifest"]),
        "seasons": len(audit["seasons"]),
        "season_rows": {
            str(row["season"]): row["source_rows"] for row in audit["seasons"]
        },
        "external_sources": len(audit["external_source_catalog"]),
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
