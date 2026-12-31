"""Build a five-season chronological NFL fantasy backtest (2021-2025).

2020 is used only to form 2021 preseason priors. Each evaluation season starts
with the immediately preceding season's data; within-season learning uses only
earlier finalized weeks. Historical weekly roster snapshots are eligibility
proxies because their exact capture timestamps are not published.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path

try:
    from .build_2026_backtest_input import (
        BASE, SCORING_FORMAT, SKILL_POSITIONS, POSITION_MAP,
        fetch, csv_rows, number, kickoff_for, completed, canonical_team,
        team_id_for_target_season,
        load_long_td_counts, player_points, defense_points, index_games,
        season_scores,
    )
except ImportError:  # direct script execution puts scripts/ on sys.path
    from build_2026_backtest_input import (
        BASE, SCORING_FORMAT, SKILL_POSITIONS, POSITION_MAP,
        fetch, csv_rows, number, kickoff_for, completed, canonical_team,
        team_id_for_target_season, load_long_td_counts, player_points,
        defense_points, index_games,
        season_scores,
    )

FIRST_TEST_SEASON = 2021
LAST_TEST_SEASON = 2025
PRIOR_SEASON = FIRST_TEST_SEASON - 1


def data_urls() -> dict[str, str]:
    urls = {
        "games": f"{BASE}/schedules/games.csv",
        "players": f"{BASE}/players/players.csv",
    }
    for season in range(PRIOR_SEASON, LAST_TEST_SEASON + 1):
        urls[f"player_{season}"] = f"{BASE}/stats_player/stats_player_week_{season}.csv"
        urls[f"team_{season}"] = f"{BASE}/stats_team/stats_team_week_{season}.csv"
        urls[f"pbp_{season}"] = f"{BASE}/pbp/play_by_play_{season}.parquet"
        if season >= FIRST_TEST_SEASON:
            urls[f"rosters_{season}"] = (
                f"{BASE}/weekly_rosters/roster_weekly_{season}.csv"
            )
    return urls


def _validate_headers(headers: list[str], required: set[str], label: str) -> None:
    missing = required - set(headers)
    if missing:
        raise RuntimeError(f"{label} schema missing required fields: {sorted(missing)}")


PLAYER_FIELDS = {
    "player_id", "game_id", "season", "week", "season_type", "position",
    "passing_yards", "passing_tds", "passing_interceptions",
    "rushing_yards", "rushing_tds", "receptions", "receiving_yards",
    "receiving_tds", "special_teams_tds", "fg_made_40_49", "fg_made_50_59",
    "fg_made_0_19", "fg_made_20_29", "fg_made_30_39", "fg_made_60_",
    "pat_made", "pat_missed", "sack_fumbles_lost", "rushing_fumbles_lost",
    "receiving_fumbles_lost", "passing_2pt_conversions",
    "rushing_2pt_conversions", "receiving_2pt_conversions",
    "fumble_recovery_tds", "fumbles_lost_total",
}
TEAM_FIELDS = {
    "game_id", "season", "week", "season_type", "team", "def_sacks",
    "def_interceptions", "fumble_recovery_opp", "def_safeties", "def_punt_blocks",
    "def_pat_blocks", "def_fg_blocks", "def_tds", "special_teams_tds", "def_2pt_made",
}
ROSTER_FIELDS = {
    "season", "week", "game_type", "team", "position", "status",
    "status_description_abbr", "gsis_id", "full_name",
}


def _position(value: object) -> str:
    raw = str(value or "").upper()
    return POSITION_MAP.get(raw, raw)


def _rookie_years(players_rows: list[dict]) -> dict[str, int]:
    result = {}
    for row in players_rows:
        player_id = str(row.get("gsis_id") or "").strip()
        raw = row.get("rookie_season") or row.get("draft_year") or row.get("rookie_year")
        if not player_id:
            continue
        try:
            result[player_id] = int(raw)
        except (TypeError, ValueError):
            continue
    return result


def _prior_profiles(
    prior_season: int,
    player_rows: list[dict],
    team_rows: list[dict],
    games_by_id: dict,
    long_tds: dict,
    rookie_year: dict[str, int],
) -> tuple[dict, dict, dict, dict, dict]:
    player_scores, defense_scores = season_scores(
        player_rows, team_rows, games_by_id, long_tds, prior_season
    )
    positions = {}
    for row in player_rows:
        if int(row.get("season") or 0) != prior_season:
            continue
        player_id = str(row.get("player_id") or "").strip()
        pos = _position(row.get("position"))
        if player_id and pos in SKILL_POSITIONS:
            positions[player_id] = pos

    means = {
        player_id: sum(values) / len(values)
        for player_id, values in player_scores.items() if values
    }
    groups: dict[str, list[float]] = defaultdict(list)
    rookies: dict[str, list[float]] = defaultdict(list)
    for player_id, average in means.items():
        pos = positions.get(player_id)
        if pos and len(player_scores[player_id]) >= 4:
            groups[pos].append(average)
            if rookie_year.get(player_id) == prior_season:
                rookies[pos].append(average)
    position_prior = {
        pos: sum(values) / len(values) for pos, values in groups.items() if values
    }
    rookie_prior = {
        pos: sum(values) / len(values) for pos, values in rookies.items() if values
    }
    defense_prior = {
        team: sum(values) / len(values)
        for team, values in defense_scores.items() if values
    }
    all_defense = [value for values in defense_scores.values() for value in values]
    league_defense_prior = (
        sum(all_defense) / len(all_defense) if all_defense else 0.0
    )
    return player_scores, positions, position_prior, rookie_prior, {
        "team": defense_prior, "league": league_defense_prior,
    }


def build_season_payload(
    season: int,
    *,
    downloaded: dict[str, bytes],
    manifest: dict,
    games_rows: list[dict],
    games_by_id: dict,
    players_rows: list[dict],
) -> dict:
    prior_season = season - 1
    player_headers_prior, player_rows_prior = csv_rows(
        downloaded[f"player_{prior_season}"], f"{prior_season} player stats"
    )
    player_headers, player_rows = csv_rows(
        downloaded[f"player_{season}"], f"{season} player stats"
    )
    team_headers_prior, team_rows_prior = csv_rows(
        downloaded[f"team_{prior_season}"], f"{prior_season} team stats"
    )
    team_headers, team_rows = csv_rows(
        downloaded[f"team_{season}"], f"{season} team stats"
    )
    roster_headers, roster_rows = csv_rows(
        downloaded[f"rosters_{season}"], f"{season} weekly rosters"
    )
    _validate_headers(player_headers_prior, PLAYER_FIELDS, f"{prior_season} player stats")
    _validate_headers(player_headers, PLAYER_FIELDS, f"{season} player stats")
    _validate_headers(team_headers_prior, TEAM_FIELDS, f"{prior_season} team stats")
    _validate_headers(team_headers, TEAM_FIELDS, f"{season} team stats")
    _validate_headers(roster_headers, ROSTER_FIELDS, f"{season} weekly rosters")

    long_prior = load_long_td_counts(downloaded[f"pbp_{prior_season}"], prior_season)
    long_current = load_long_td_counts(downloaded[f"pbp_{season}"], season)
    rookie_year = _rookie_years(players_rows)
    prior = _prior_profiles(
        prior_season, player_rows_prior, team_rows_prior, games_by_id,
        long_prior, rookie_year,
    )
    player_scores, player_positions, position_prior, rookie_prior, defense_profile = prior
    defense_prior = {
        team_id_for_target_season(
            str(team).removeprefix("DST:"), prior_season, season
        ): value
        for team, value in defense_profile["team"].items()
    }
    league_defense_prior = defense_profile["league"]

    season_games = [
        row for row in games_rows
        if int(row.get("season") or 0) == season
        and str(row.get("game_type") or "").upper() == "REG"
    ]
    games_by_week: dict[int, list[dict]] = defaultdict(list)
    for game in season_games:
        games_by_week[int(game.get("week") or 0)].append(game)
    completed_weeks = sorted(
        week for week, rows in games_by_week.items()
        if rows and all(completed(row) for row in rows)
    )
    if not completed_weeks:
        raise RuntimeError(f"{season}: no fully completed regular-season weeks")

    player_actuals: dict[int, dict] = defaultdict(dict)
    for row in player_rows:
        if int(row.get("season") or 0) != season or str(row.get("season_type") or "") != "REG":
            continue
        week = int(row.get("week") or 0)
        if week not in completed_weeks:
            continue
        player_id = str(row.get("player_id") or "").strip()
        pos = _position(row.get("position"))
        game = games_by_id.get(str(row.get("game_id") or ""))
        if not player_id or pos not in SKILL_POSITIONS or not game or not completed(game):
            continue
        _, points = player_points(row, long_current, week)
        player_actuals[week][player_id] = (
            pos, points, kickoff_for(game) + timedelta(hours=6),
            "nflverse:weekly_player_stats;finality=kickoff+6h-estimated",
        )

    defense_actuals: dict[int, dict] = defaultdict(dict)
    for row in team_rows:
        if int(row.get("season") or 0) != season or str(row.get("season_type") or "") != "REG":
            continue
        week = int(row.get("week") or 0)
        if week not in completed_weeks:
            continue
        game = games_by_id.get(str(row.get("game_id") or ""))
        if not game or not completed(game):
            continue
        team = canonical_team(row.get("team"), season)
        if team == str(game.get("home_team") or "").upper():
            allowed = number(game, "away_score")
        elif team == str(game.get("away_team") or "").upper():
            allowed = number(game, "home_score")
        else:
            continue
        defense_actuals[week][team] = (
            defense_points(row, allowed), kickoff_for(game) + timedelta(hours=6)
        )

    actual_results = []
    defense_coverage = {}
    for week in completed_weeks:
        expected_teams = {
            str(team or "").upper()
            for game in games_by_week[week]
            for team in (game.get("home_team"), game.get("away_team"))
            if str(team or "").strip()
        }
        observed_teams = set(defense_actuals[week])
        unexpected_teams = sorted(observed_teams - expected_teams)
        if unexpected_teams:
            raise RuntimeError(
                f"{season} week {week}: unexpected DST teams in source: {unexpected_teams}"
            )
        missing_teams = sorted(expected_teams - observed_teams)
        defense_coverage[str(week)] = {
            "expected_teams": len(expected_teams),
            "observed_teams": len(observed_teams),
            "coverage_rate": (
                round(len(observed_teams) / len(expected_teams), 4)
                if expected_teams else None
            ),
            "missing_teams": missing_teams,
            "status": "complete" if not missing_teams else "partial_source_coverage",
            "policy": "missing team-defense outcomes remain missing; never impute zero",
        }
        for player_id, (pos, points, final_at, source) in player_actuals[week].items():
            actual_results.append({
                "player_id": player_id, "position": pos, "week": week,
                "actual_points": round(points, 4), "finalized_at": final_at.isoformat(),
                "source": source, "final": True,
            })
        for team, (points, final_at) in defense_actuals[week].items():
            actual_results.append({
                "player_id": f"DST:{team}", "position": "DEF", "week": week,
                "actual_points": round(points, 4), "finalized_at": final_at.isoformat(),
                "source": "nflverse:weekly_team_stats+schedule;finality=kickoff+6h-estimated",
                "final": True,
            })

    weeks_input = []
    eligible_counts = {}
    for week in completed_weeks:
        games = games_by_week[week]
        earliest_kickoff = min(kickoff_for(game) for game in games)
        issued_at = earliest_kickoff - timedelta(hours=24)
        team_kickoffs = {}
        for game in games:
            kickoff = kickoff_for(game).isoformat()
            team_kickoffs[str(game.get("home_team") or "").upper()] = kickoff
            team_kickoffs[str(game.get("away_team") or "").upper()] = kickoff

        candidates = {}
        ambiguous_ids = set()
        for row in roster_rows:
            try:
                if int(row.get("season") or 0) != season or int(row.get("week") or 0) != week:
                    continue
            except (TypeError, ValueError):
                continue
            if str(row.get("game_type") or "REG").upper() != "REG":
                continue
            player_id = str(row.get("gsis_id") or "").strip()
            team = str(row.get("team") or "").upper()
            pos = _position(row.get("position"))
            name = str(row.get("full_name") or "").strip()
            if not player_id or not name or pos not in SKILL_POSITIONS or team not in team_kickoffs:
                continue
            if player_id in ambiguous_ids:
                continue
            if player_id in candidates:
                candidates.pop(player_id, None)
                ambiguous_ids.add(player_id)
                continue
            status = str(
                row.get("status_description_abbr") or row.get("status") or ""
            ).strip().upper()
            if status in {"INA", "INACTIVE", "RES", "IR", "PUP", "NFI", "SUS", "CUT"}:
                continue
            average = (
                sum(player_scores[player_id]) / len(player_scores[player_id])
                if player_positions.get(player_id) == pos and player_scores.get(player_id)
                else None
            )
            if average is not None:
                n = len(player_scores[player_id])
                pos_mean = position_prior.get(pos, 0.0)
                preseason = (n / (n + 4.0)) * average + (4.0 / (n + 4.0)) * pos_mean
            else:
                preseason = rookie_prior.get(pos, position_prior.get(pos, 0.0))
            candidates[player_id] = {
                "player_id": player_id, "position": pos, "name": name,
                "preseason_prior": round(float(preseason), 4),
                "kickoff_at": team_kickoffs[team],
                "source_snapshot": f"nflverse:roster_weekly_{season}+stats_{prior_season}",
            }

        for game in games:
            for team in (
                str(game.get("home_team") or "").upper(),
                str(game.get("away_team") or "").upper(),
            ):
                if team:
                    candidates[f"DST:{team}"] = {
                        "player_id": f"DST:{team}", "position": "DEF",
                        "name": f"{team} Defense",
                        "preseason_prior": round(
                            float(defense_prior.get(team, league_defense_prior)), 4
                        ),
                        "kickoff_at": team_kickoffs[team],
                        "source_snapshot": f"nflverse:team_stats_{prior_season}+schedule",
                    }

        player_list = list(candidates.values())
        if not player_list:
            continue
        for candidate in player_list:
            player_id = candidate["player_id"]
            if candidate["position"] == "DEF" or player_id in player_actuals[week]:
                continue
            kickoff = candidate["kickoff_at"]
            actual_results.append({
                "player_id": player_id, "position": candidate["position"],
                "week": week, "actual_points": 0.0,
                "finalized_at": (
                    datetime.fromisoformat(kickoff) + timedelta(hours=6)
                ).isoformat(),
                "source": "nflverse:weekly_roster_no_player_stats_row;zero_inferred",
                "final": True,
            })
        game_context = []
        for game in games:
            game_context.append({
                "game_id": str(game.get("game_id") or ""),
                "old_game_id": str(game.get("old_game_id") or ""),
                "home_team": str(game.get("home_team") or ""),
                "away_team": str(game.get("away_team") or ""),
                "kickoff_at": kickoff_for(game).isoformat(),
                "stadium": game.get("stadium"),
                "roof": game.get("roof"),
                "surface": game.get("surface"),
                "temperature_f": number(game, "temp", default=None) if game.get("temp") not in (None, "") else None,
                "wind_mph": number(game, "wind", default=None) if game.get("wind") not in (None, "") else None,
                "home_rest_days": number(game, "home_rest", default=None) if game.get("home_rest") not in (None, "") else None,
                "away_rest_days": number(game, "away_rest", default=None) if game.get("away_rest") not in (None, "") else None,
                "closing_spread_line": number(game, "spread_line", default=None) if game.get("spread_line") not in (None, "") else None,
                "closing_total_line": number(game, "total_line", default=None) if game.get("total_line") not in (None, "") else None,
                "home_moneyline": number(game, "home_moneyline", default=None) if game.get("home_moneyline") not in (None, "") else None,
                "away_moneyline": number(game, "away_moneyline", default=None) if game.get("away_moneyline") not in (None, "") else None,
                "home_coach": game.get("home_coach"),
                "away_coach": game.get("away_coach"),
                "referee": game.get("referee"),
                "timing_policy": {
                    "temperature_wind": "game-time observation; postgame explanatory only",
                    "closing_lines": "closing market values; benchmark only, not a pre-cutoff feature",
                    "rest_days": "schedule-derived; candidate pregame feature pending source timestamp audit",
                    "coach_referee": "historical schedule metadata; not admitted as feature without as-of provenance",
                },
            })
        weeks_input.append({
            "week": week, "issued_at": issued_at.isoformat(),
            "players": player_list,
            "game_context": game_context,
            "eligibility_source": (
                f"nflverse weekly roster snapshot {season}; exact capture timestamp unavailable"
            ),
        })
        eligible_counts[str(week)] = {"players": len(player_list)}

    if len(weeks_input) != len(completed_weeks):
        raise RuntimeError(
            f"{season}: candidate pools missing for completed weeks "
            f"{sorted(set(completed_weeks) - set(int(w['week']) for w in weeks_input))}"
        )
    return {
        "season": season,
        "scoring_format": SCORING_FORMAT,
        "weeks": weeks_input,
        "actual_results": actual_results,
        "data_manifest": manifest,
        "coverage": {
            "completed_weeks": completed_weeks,
            "eligible_pool_counts": eligible_counts,
            "actual_result_count": len(actual_results),
            "player_stat_rows": len(player_rows),
            "team_stat_rows": len(team_rows),
            "weekly_roster_rows": len(roster_rows),
            "defense_coverage_by_week": defense_coverage,
            "defense_weeks_with_missing_team_outcomes": [
                int(week) for week, item in defense_coverage.items()
                if item["status"] != "complete"
            ],
        },
        "methodology_notes": [
            f"Season {season} preseason priors use {prior_season} data only.",
            "Within-season learning uses only earlier weeks finalized before each forecast cutoff.",
            "Candidate pools use historical weekly rosters; source capture timestamps are not published.",
            "No historical injury/news/odds/weather snapshots are used without verifiable point-in-time timestamps.",
            "40+ TD bonuses are derived from season-specific play-by-play.",
            "K and DEF scoring follows the saved Return of the Masters scoring rules.",
            "nflverse row-level publication/finality timestamps are unavailable; kickoff+6h is an explicit estimate.",
            "No future seasons or target-week actuals enter that week's pregame forecasts.",
        ],
    }


def build() -> dict:
    urls = data_urls()
    downloaded = {name: fetch(url) for name, url in urls.items()}
    manifest = {
        name: {"url": urls[name], "sha256": hashlib.sha256(payload).hexdigest(),
               "bytes": len(payload)}
        for name, payload in downloaded.items()
    }
    _headers, games_rows = csv_rows(downloaded["games"], "schedule")
    games_by_id, _ = index_games(games_rows)
    _players_headers, players_rows = csv_rows(downloaded["players"], "player directory")
    seasons = [
        build_season_payload(
            season, downloaded=downloaded, manifest=manifest,
            games_rows=games_rows, games_by_id=games_by_id, players_rows=players_rows,
        )
        for season in range(FIRST_TEST_SEASON, LAST_TEST_SEASON + 1)
    ]
    return {
        "status": "five_season_inputs_built",
        "first_test_season": FIRST_TEST_SEASON,
        "last_test_season": LAST_TEST_SEASON,
        "prior_only_season": PRIOR_SEASON,
        "scoring_format": SCORING_FORMAT,
        "data_manifest": manifest,
        "seasons": seasons,
        "limitations": [
            "Five completed regular seasons are tested: 2021-2025; 2020 is prior-only baseline data.",
            "Weekly roster snapshots are eligibility proxies, not exact point-in-time waiver/player-pool captures.",
            "Kickoff+6h is estimated result finality, not provider publication time.",
            "Historical timestamped injury, weather, betting-market, depth-chart and waiver data are not reconstructed.",
            "This evaluates point projections and player rankings, not league-specific win probability or roster-constrained lineup decisions.",
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    payload = build()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(json.dumps({
        "status": payload["status"],
        "seasons": {
            str(item["season"]): item["coverage"] for item in payload["seasons"]
        },
        "manifest_entries": len(payload["data_manifest"]),
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
