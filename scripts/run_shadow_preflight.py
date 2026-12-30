"""Read-only D.N.A. shadow readiness preflight for both isolated Yahoo leagues.

The runner fetches public NFL evidence once, then evaluates each Yahoo league
separately. It never calls a Yahoo write endpoint and never emits roster names,
raw XML, tokens, or provider payloads.
"""
from __future__ import annotations

import json
import os
from dataclasses import replace
import sys
from pathlib import Path
from datetime import datetime, timezone, timedelta

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dna.market_feed import ESPNMarketAdapter
from dna.models import EvidenceStatus
from dna.nflverse_contracts import NflverseContractsAdapter, normalize_contract_history
from dna.nflverse_public import NflverseInjuryFeedConfig, NflverseInjuryReportAdapter
from dna.shadow_readiness import NFLSourceSnapshot, evaluate_shadow_readiness
from dna.shadow_sources import (
    snapshot_from_contracts, snapshot_from_injuries, snapshot_from_markets,
    snapshot_from_usage, snapshot_from_transactions, snapshot_from_weather,
    snapshot_from_team_standings,
)
from dna.snap_counts_feed import NflverseSnapCountsAdapter
from dna.snap_usage import build_snap_usage_trends
from dna.player_stats_feed import NflversePlayerStatsAdapter
from dna.player_usage import build_player_usage_trends
from dna.stadium_registry import NflStadiumRegistryAdapter
from dna.transaction_feed import ESPNTransactionAdapter, TransactionFeedResult
from dna.transaction_resolution import resolve_transaction_for_league
from dna.team_standings_feed import ESPNStandingsAdapter
from dna.team_motivation import assess_team_motivation
from dna.weather_feed import OpenMeteoStadiumWeatherAdapter
from dna.weather_orchestrator import fetch_week_weather
from dna.yahoo_api import YahooFantasyReadOnlyClient
from dna.yahoo_projection_baseline import build_yahoo_rolling_baselines
from dna.yahoo_scoring_validation import validate_yahoo_player_points
from dna.matchup_baseline import build_matchup_baselines, build_team_lineup_baselines


LEAGUES = ("470.l.131831", "470.l.1308208")


def _ints(name: str, default: str) -> list[int]:
    return [int(item.strip()) for item in os.environ.get(name, default).split(",") if item.strip()]


def _failed(key: str, name: str, now: datetime) -> NFLSourceSnapshot:
    return NFLSourceSnapshot(
        source_key=key, evidence_status=EvidenceStatus.UNKNOWN,
        retrieved_at=now, record_count=0, complete=False, source_name=name,
    )



def _fetch_player_baselines(client, league_truth, player_keys, target_week):
    league_key = league_truth.league_key
    historical_results = []
    for historical_week in range(max(1, target_week - 4), target_week):
        try:
            historical_results.append(client.fetch_weekly_player_points(
                league_key, player_keys, historical_week, chunk_size=100
            ))
        except Exception as exc:
            print(
                "SHADOW_PLAYER_POINTS_ERROR "
                f"league_key={league_key} week={historical_week} "
                f"error_type={type(exc).__name__}"
            )
    baselines = build_yahoo_rolling_baselines(
        historical_results, league_key=league_key,
        player_keys=player_keys, target_week=target_week,
        min_appearances=3, max_appearances=3,
    )
    validations = tuple(
        validate_yahoo_player_points(item, league_truth)
        for result in historical_results for item in result.players
        if item.points is not None
    )
    checked = sum(item.status in {"consistent", "mismatch"} for item in validations)
    mismatches = sum(item.status == "mismatch" for item in validations)
    incomplete = sum(item.status == "incomplete_stat_payload" for item in validations)
    available = sum(item.status == "baseline_available" for item in baselines)
    print(
        "SHADOW_PLAYER_BASELINES "
        f"league_key={league_key} roster_players={len(player_keys)} "
        f"baseline_available={available} "
        f"insufficient_history={len(baselines) - available} "
        "baseline_type=rolling_actual_league_scoring confidence=low"
    )
    print(
        "SHADOW_SCORING_VALIDATION "
        f"league_key={league_key} checked={checked} mismatches={mismatches} "
        f"incomplete_stat_payloads={incomplete} tolerance=0.05"
    )
    return baselines, (checked, mismatches, incomplete)


def _public_nfl_sources(season: int, week: int, now: datetime) -> tuple[tuple[NFLSourceSnapshot, ...], TransactionFeedResult | None]:
    snapshots: dict[str, NFLSourceSnapshot] = {}
    transaction_result = None

    try:
        injury = NflverseInjuryReportAdapter(
            NflverseInjuryFeedConfig(season, timeout_seconds=30)
        ).fetch_snapshot()
        snapshots["injuries"] = snapshot_from_injuries(
            injury.updates, retrieved_at=injury.retrieved_at, complete=injury.complete
        )
    except Exception as exc:
        print(f"SHADOW_SOURCE_ERROR source=injuries error_type={type(exc).__name__}")
        snapshots["injuries"] = _failed("injuries", "nflverse-injury-reports", now)

    try:
        parents = NflverseContractsAdapter(timeout_seconds=60).fetch_records()
        history = normalize_contract_history(parents)
        retrieved = (
            min(item.evidence.retrieved_at for item in parents) if parents else now
        )
        snapshots["contracts"] = snapshot_from_contracts(
            history, retrieved_at=retrieved, complete=bool(parents and history)
        )
    except Exception as exc:
        print(f"SHADOW_SOURCE_ERROR source=contracts error_type={type(exc).__name__}")
        snapshots["contracts"] = _failed("contracts", "nflverse-historical-contracts", now)

    try:
        snap_counts = NflverseSnapCountsAdapter(season, timeout_seconds=45).fetch_records()
        player_stats = NflversePlayerStatsAdapter(season, timeout_seconds=45).fetch_records()
        snapshots["usage"] = snapshot_from_usage(snap_counts, player_stats)
        print(
            "SHADOW_USAGE_DETAIL "
            f"snap_records={len(snap_counts.records)} "
            f"player_stat_records={len(player_stats.records)} "
            f"unresolved_snap_ids={snap_counts.unresolved_identity_count} "
            f"unresolved_player_ids={player_stats.unresolved_identity_count} "
            f"snap_rejected={len(snap_counts.rejected_rows)} "
            f"player_stats_rejected={len(player_stats.rejected_rows)} "
            f"snap_trends={len(build_snap_usage_trends(snap_counts.records))} "
            f"player_trends={len(build_player_usage_trends(player_stats.records))}"
        )
    except Exception as exc:
        print(f"SHADOW_SOURCE_ERROR source=usage error_type={type(exc).__name__}")
        snapshots["usage"] = _failed("usage", "nflverse-pfr-snap-counts", now)

    try:
        transaction_result = ESPNTransactionAdapter(timeout_seconds=30).fetch_transactions()
        snapshots["transactions"] = snapshot_from_transactions(transaction_result)
    except Exception as exc:
        print(f"SHADOW_SOURCE_ERROR source=transactions error_type={type(exc).__name__}")
        snapshots["transactions"] = _failed("transactions", "espn-public-nfl-transactions", now)

    try:
        standings = ESPNStandingsAdapter(timeout_seconds=20).fetch_standings(season)
        snapshots["team_context"] = snapshot_from_team_standings(standings)
        motivation = assess_team_motivation(standings.teams)
        print(
            "SHADOW_TEAM_CONTEXT "
            f"teams={len(standings.teams)} complete={str(standings.complete).lower()} "
            f"clinch_markers={sum(item.status == 'playoffs_clinched' for item in motivation)} "
            f"eliminated_markers={sum(item.status == 'eliminated' for item in motivation)} "
            f"unconfirmed={sum(item.status == 'not_confirmed' for item in motivation)} "
            f"conflicts={sum(item.status == 'conflicting_standings_markers' for item in motivation)} "
            "rest_predictions=0"
        )
    except Exception as exc:
        print(f"SHADOW_SOURCE_ERROR source=team_context error_type={type(exc).__name__}")
        snapshots["team_context"] = _failed("team_context", "espn-public-nfl-standings", now)

    market = None
    try:
        market = ESPNMarketAdapter(timeout_seconds=20).fetch_week(season, week)
        snapshots["markets"] = snapshot_from_markets(market)
    except Exception as exc:
        print(f"SHADOW_SOURCE_ERROR source=markets error_type={type(exc).__name__}")
        snapshots["markets"] = _failed("markets", "espn-public-market-lines", now)

    try:
        stadiums = NflStadiumRegistryAdapter(timeout_seconds=20).fetch_current_stadiums()
        if market is None:
            raise ValueError("market schedule unavailable")
        weather_now = datetime.now(timezone.utc)
        weather = fetch_week_weather(
            market, stadiums, OpenMeteoStadiumWeatherAdapter(timeout_seconds=45), now=weather_now
        )
        forecasts = tuple(item.weather for item in weather.forecasts)
        expected = max(1, weather.expected_games)
        snapshots["weather"] = snapshot_from_weather(
            forecasts, expected_games=expected, retrieved_at=weather.retrieved_at
        )
        if weather.rejected_events:
            print("SHADOW_WEATHER_REJECTIONS " + repr(weather.rejected_events[:10]))
    except Exception as exc:
        print(f"SHADOW_SOURCE_ERROR source=weather error_type={type(exc).__name__}")
        snapshots["weather"] = _failed("weather", "open-meteo-stadium-forecast", now)

    return tuple(snapshots[key] for key in (
        "injuries", "transactions", "usage", "weather", "markets", "contracts", "team_context"
    )), transaction_result


def main() -> int:
    token = os.environ.get("YAHOO_ACCESS_TOKEN", "")
    if not token:
        report = {
            "ready": False,
            "shadow_only": True,
            "provider_write_actions": 0,
            "reason": "YAHOO_ACCESS_TOKEN_not_configured",
            "leagues": [],
        }
        Path("shadow_preflight_report.json").write_text(
            json.dumps(report, indent=2, sort_keys=True), encoding="utf-8"
        )
        print("SHADOW_PREFLIGHT_SKIPPED reason=YAHOO_ACCESS_TOKEN_not_configured")
        return 0

    season = datetime.now(timezone.utc).year
    week = int(os.environ.get("YAHOO_TARGET_WEEK", "16"))
    weeks = _ints("YAHOO_WEEKS", str(week))
    team_ids = _ints("YAHOO_TEAM_IDS", "1,2,3,4,5,6,7,8,9,10,11,12")
    league_keys = tuple(
        item.strip() for item in os.environ.get("YAHOO_LEAGUE_KEYS", ",".join(LEAGUES)).split(",")
        if item.strip()
    )
    if set(league_keys) != set(LEAGUES):
        raise SystemExit("SHADOW_PREFLIGHT_ERROR unexpected league key set")

    weather_now = datetime.now(timezone.utc)
    nfl_sources, transaction_result = _public_nfl_sources(season, week, weather_now)
    client = YahooFantasyReadOnlyClient(token)
    reports = []
    for league_key in LEAGUES:
        expected_keys = tuple(f"{league_key}.t.{team_id}" for team_id in team_ids)
        truth_snapshot = None
        truth = None
        league_error = None
        try:
            truth = client.fetch_normalized_league_truth(
                league_key, expected_keys, week
            )
            roster_player_keys = tuple(
                player.player_key
                for roster in truth.rosters
                for player in roster.players
            )
            player_baselines, scoring_validation = _fetch_player_baselines(
                client, truth, roster_player_keys, week
            )
            if transaction_result is not None:
                resolutions = tuple(
                    resolve_transaction_for_league(
                        item, league_key=league_key, rosters=truth.rosters
                    )
                    for item in transaction_result.transactions
                )
                print(
                    "SHADOW_TRANSACTION_LINKAGE "
                    f"league_key={league_key} "
                    f"resolved={sum(item.status == 'resolved' for item in resolutions)} "
                    f"ambiguous={sum(item.status == 'ambiguous' for item in resolutions)} "
                    f"unmatched={sum(item.status == 'unmatched' for item in resolutions)}"
                )
            schedule = client.fetch_team_matchups(league_key, expected_keys, weeks)
            team_baselines = build_team_lineup_baselines(
                truth.rosters, player_baselines, league_key=league_key, week=week
            )
            matchup_baselines = build_matchup_baselines(
                schedule, team_baselines, league_key=league_key, week=week
            )
            incomplete_matchups = sum(not item.complete for item in matchup_baselines)
            print(
                "SHADOW_MATCHUP_BASELINES "
                f"league_key={league_key} week={week} "
                f"matchups={len(matchup_baselines)} "
                f"complete={len(matchup_baselines) - incomplete_matchups} "
                f"incomplete={incomplete_matchups} "
                "win_probabilities=not_generated baseline_type=rolling_actual_current_lineup"
            )
            truth_snapshot = replace(
                truth.as_readiness_snapshot(schedule),
                scoring_points_checked=scoring_validation[0],
                scoring_points_mismatches=scoring_validation[1],
                scoring_points_incomplete=scoring_validation[2],
                target_week_matchup_count=len(matchup_baselines),
                target_week_matchup_incomplete_count=incomplete_matchups,
            )
        except Exception as exc:
            league_error = type(exc).__name__
        evaluated_at = datetime.now(timezone.utc)
        result = evaluate_shadow_readiness(
            league_key=league_key,
            target_week=week,
            expected_team_keys=expected_keys,
            league_truth=truth_snapshot,
            nfl_sources=nfl_sources,
            now=evaluated_at,
            require_available_players=False,
            max_age=timedelta(hours=24),
        )
        reports.append({
            "league_key": league_key,
            "ready": result.ready,
            "league_error_type": league_error,
            "blockers": result.blockers,
            "warnings": result.warnings,
            "source_keys": result.source_keys,
            "target_week": week,
        })
    report = {
        "ready": all(item["ready"] for item in reports),
        "shadow_only": True,
        "provider_write_actions": 0,
        "raw_roster_payloads_logged": False,
        "leagues": reports,
    }
    Path("shadow_preflight_report.json").write_text(
        json.dumps(report, indent=2, sort_keys=True), encoding="utf-8"
    )
    print(json.dumps(report, sort_keys=True))
    return 0 if report["ready"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
