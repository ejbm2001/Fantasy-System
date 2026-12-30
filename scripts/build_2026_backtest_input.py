"""Build a chronological 2026 blind-backtest input from public nflverse releases.

All projections are generated from 2025-only priors plus finalized earlier 2026
weeks. Current-week actuals are never used to form that week's player pool or
projection. Historical weekly roster snapshots are an eligibility proxy: the
release does not publish exact per-row capture timestamps.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import math
from collections import defaultdict
from datetime import datetime, timedelta
from statistics import mean
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

import pyarrow.parquet as pq

BASE = "https://github.com/nflverse/nflverse-data/releases/download"
EASTERN = ZoneInfo("America/New_York")
SKILL_POSITIONS = {"QB", "RB", "WR", "TE", "K"}
POSITION_MAP = {"FB": "RB", "HB": "RB"}
SCORING_FORMAT = "Return of the Masters (Yahoo league 131831)"

URLS = {
    "player_2025": f"{BASE}/stats_player/stats_player_week_2025.csv",
    "player_2026": f"{BASE}/stats_player/stats_player_week_2026.csv",
    "team_2025": f"{BASE}/stats_team/stats_team_week_2025.csv",
    "team_2026": f"{BASE}/stats_team/stats_team_week_2026.csv",
    "rosters_2026": f"{BASE}/weekly_rosters/roster_weekly_2026.csv",
    "injuries_2026": f"{BASE}/injuries/injuries_2026.csv",
    "games": f"{BASE}/schedules/games.csv",
    "pbp_2025": f"{BASE}/pbp/play_by_play_2025.parquet",
    "pbp_2026": f"{BASE}/pbp/play_by_play_2026.parquet",
    "players": f"{BASE}/players/players.csv",
}


def fetch(url: str) -> bytes:
    request = Request(url, headers={
        "User-Agent": "DNA-Fantasy-Intelligence/0.1",
        "Accept": "*/*",
    })
    with urlopen(request, timeout=90) as response:
        if response.status != 200:
            raise RuntimeError(f"download failed: HTTP {response.status}: {url}")
        return response.read()


def csv_rows(payload: bytes, label: str) -> tuple[list[str], list[dict[str, str]]]:
    try:
        reader = csv.DictReader(io.StringIO(payload.decode("utf-8-sig")))
        if not reader.fieldnames:
            raise ValueError("missing CSV header")
        return list(reader.fieldnames), list(reader)
    except (UnicodeDecodeError, csv.Error, ValueError) as exc:
        raise RuntimeError(f"{label} is not a valid UTF-8 CSV") from exc


def number(row: dict, *names: str, default: float = 0.0) -> float:
    for name in names:
        if name in row:
            value = row.get(name)
            if value is None or str(value).strip().casefold() in {"", "na", "n/a", "nan", "none", "null"}:
                return default
            try:
                parsed = float(value)
            except (TypeError, ValueError) as exc:
                raise ValueError(f"{name} must be numeric") from exc
            if not math.isfinite(parsed):
                raise ValueError(f"{name} must be finite")
            return parsed
    return default


def truth(value: object) -> bool:
    return str(value).strip().casefold() in {"1", "true", "t", "yes"}


def kickoff_for(game: dict) -> datetime:
    date = str(game.get("gameday") or game.get("game_date") or "").strip()
    time = str(game.get("gametime") or "").strip()
    if not date or not time:
        raise ValueError(f"schedule row lacks date/time for {game.get('game_id')}")
    parsed = None
    for pattern in ("%Y-%m-%d %H:%M", "%Y-%m-%d %I:%M %p"):
        try:
            parsed = datetime.strptime(f"{date} {time}", pattern)
            break
        except ValueError:
            continue
    if parsed is None:
        raise ValueError(f"unrecognized schedule kickoff time: {date} {time}")
    return parsed.replace(tzinfo=EASTERN).astimezone(ZoneInfo("UTC"))


def completed(game: dict) -> bool:
    status = str(game.get("game_status") or game.get("status") or "").strip().casefold()
    has_scores = bool(str(game.get("home_score") or "").strip()) and bool(
        str(game.get("away_score") or "").strip()
    )
    if not has_scores:
        return False
    if status:
        return status.startswith("final") or status in {"completed", "complete"}
    return True


def load_long_td_counts(payload: bytes, season: int) -> dict[tuple[str, int, str], int]:
    try:
        parquet = pq.read_table(io.BytesIO(payload))
        available = set(parquet.column_names)
        required = {
            "season", "week", "season_type", "yards_gained", "pass_touchdown",
            "rush_touchdown", "passer_player_id", "rusher_player_id", "receiver_player_id",
        }
        missing = required - available
        if missing:
            raise RuntimeError("play-by-play schema missing: " + ", ".join(sorted(missing)))
        rows = parquet.select(sorted(required)).to_pylist()
    except RuntimeError:
        raise
    except Exception as exc:
        raise RuntimeError(f"could not parse {season} play-by-play Parquet") from exc

    counts: dict[tuple[str, int, str], int] = defaultdict(int)
    for row in rows:
        if int(row.get("season") or 0) != season or str(row.get("season_type") or "") != "REG":
            continue
        week = int(row.get("week") or 0)
        yards = number(row, "yards_gained")
        passer = str(row.get("passer_player_id") or "").strip()
        rusher = str(row.get("rusher_player_id") or "").strip()
        receiver = str(row.get("receiver_player_id") or "").strip()
        if truth(row.get("pass_touchdown")) and yards >= 40:
            if passer:
                counts[(passer, week, "pass_td_40")] += 1
            if receiver:
                counts[(receiver, week, "rec_td_40")] += 1
        if truth(row.get("rush_touchdown")) and yards >= 40 and rusher:
            counts[(rusher, week, "rush_td_40")] += 1
    return dict(counts)


def player_points(row: dict, long_tds: dict, week: int) -> tuple[str, float]:
    player_id = str(row.get("player_id") or row.get("gsis_id") or "").strip()
    position = str(row.get("position") or "").upper()
    position = POSITION_MAP.get(position, position)
    if not player_id:
        raise ValueError("player stat row lacks GSIS player_id")
    if position == "K":
        points = (
            3 * (
                number(row, "fg_made_0_19")
                + number(row, "fg_made_20_29")
                + number(row, "fg_made_30_39")
            )
            + 4 * number(row, "fg_made_40_49")
            + 5 * (
                number(row, "fg_made_50_59")
                + number(row, "fg_made_60_", "fg_made_60")
            )
            + number(row, "pat_made")
            - number(row, "pat_missed")
        )
        return position, points

    passing_yards = number(row, "passing_yards")
    rushing_yards = number(row, "rushing_yards")
    receiving_yards = number(row, "receiving_yards")
    passing_tds = number(row, "passing_tds")
    rushing_tds = number(row, "rushing_tds")
    receiving_tds = number(row, "receiving_tds")
    points = (
        passing_yards / 25
        + 6 * passing_tds
        + (5 if passing_yards >= 320 else 0)
        + 2 * long_tds.get((player_id, week, "pass_td_40"), 0)
        - 2 * number(row, "passing_interceptions", "interceptions")
        + (rushing_yards + receiving_yards) / 10
        + 6 * (rushing_tds + receiving_tds)
        + (5 if rushing_yards >= 180 else 0)
        + (5 if receiving_yards >= 180 else 0)
        + 2 * long_tds.get((player_id, week, "rush_td_40"), 0)
        + 2 * long_tds.get((player_id, week, "rec_td_40"), 0)
        + number(row, "receptions")
        + 6 * number(row, "special_teams_tds")
        + 2 * (
            number(row, "passing_2pt_conversions")
            + number(row, "rushing_2pt_conversions")
            + number(row, "receiving_2pt_conversions")
        )
        - 2 * number(
            row, "fumbles_lost_total",
            default=(
                number(row, "sack_fumbles_lost")
                + number(row, "rushing_fumbles_lost")
                + number(row, "receiving_fumbles_lost")
            ),
        )
        + 6 * number(row, "fumble_recovery_tds")
    )
    return position, points


def defense_points(row: dict, points_allowed: float) -> float:
    allowed = int(points_allowed)
    if allowed == 0:
        pa_points = 15
    elif allowed <= 6:
        pa_points = 7
    elif allowed <= 13:
        pa_points = 4
    elif allowed <= 20:
        pa_points = 1
    elif allowed <= 27:
        pa_points = 0
    elif allowed <= 34:
        pa_points = -1
    else:
        pa_points = -5
    blocks = (
        number(row, "def_punt_blocks")
        + number(row, "def_pat_blocks")
        + number(row, "def_fg_blocks")
    )
    return (
        2 * number(row, "def_sacks")
        + 2 * number(row, "def_interceptions")
        + 2 * number(row, "fumble_recovery_opp")
        + 2 * number(row, "def_safeties")
        + 2 * blocks
        + 6 * (
            number(row, "def_tds")
            + number(row, "special_teams_tds")
        )
        + 2 * number(row, "def_2pt_made")
        + pa_points
    )


def index_games(rows: list[dict]) -> tuple[dict, dict]:
    by_game = {}
    team_week = {}
    for game in rows:
        if str(game.get("game_type") or "").upper() != "REG":
            continue
        try:
            season = int(game.get("season") or 0)
            week = int(game.get("week") or 0)
            kickoff = kickoff_for(game)
        except (TypeError, ValueError):
            continue
        by_game[str(game.get("game_id") or "")] = game
        team_week[(season, week, str(game.get("home_team") or ""))] = kickoff
        team_week[(season, week, str(game.get("away_team") or ""))] = kickoff
    return by_game, team_week


def season_scores(
    player_rows: list[dict], team_rows: list[dict], games_by_id: dict,
    long_tds: dict, season: int,
) -> tuple[dict[str, list[float]], dict[str, list[float]]]:
    player_week: dict[str, list[float]] = defaultdict(list)
    defense_week: dict[str, list[float]] = defaultdict(list)
    for row in player_rows:
        if int(row.get("season") or 0) != season or str(row.get("season_type") or "") != "REG":
            continue
        position = str(row.get("position") or "").upper()
        position = POSITION_MAP.get(position, position)
        if position not in SKILL_POSITIONS:
            continue
        week = int(row.get("week") or 0)
        player_id = str(row.get("player_id") or "").strip()
        if not player_id:
            continue
        _, points = player_points(row, long_tds, week)
        player_week[player_id].append(points)

    for row in team_rows:
        if int(row.get("season") or 0) != season or str(row.get("season_type") or "") != "REG":
            continue
        game = games_by_id.get(str(row.get("game_id") or ""))
        if not game or not completed(game):
            continue
        team = str(row.get("team") or "").upper()
        if team == str(game.get("home_team") or "").upper():
            allowed = number(game, "away_score")
        elif team == str(game.get("away_team") or "").upper():
            allowed = number(game, "home_score")
        else:
            continue
        defense_week[f"DST:{team}"].append(defense_points(row, allowed))
    return dict(player_week), dict(defense_week)


def build() -> dict:
    downloaded = {name: fetch(url) for name, url in URLS.items()}
    manifest = {
        name: {
            "url": URLS[name],
            "sha256": hashlib.sha256(payload).hexdigest(),
            "bytes": len(payload),
        }
        for name, payload in downloaded.items()
    }

    _games_headers, games_rows = csv_rows(downloaded["games"], "games")
    games_by_id, _team_kickoffs = index_games(games_rows)
    player_headers_2025, player_rows_2025 = csv_rows(downloaded["player_2025"], "2025 player stats")
    player_headers_2026, player_rows_2026 = csv_rows(downloaded["player_2026"], "2026 player stats")
    team_headers_2025, team_rows_2025 = csv_rows(downloaded["team_2025"], "2025 team stats")
    team_headers_2026, team_rows_2026 = csv_rows(downloaded["team_2026"], "2026 team stats")
    roster_headers, roster_rows = csv_rows(downloaded["rosters_2026"], "2026 weekly rosters")
    injury_headers, injury_rows = csv_rows(downloaded["injuries_2026"], "2026 injuries")
    _players_headers, players_rows = csv_rows(downloaded["players"], "player directory")

    required_player_fields = {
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
    for label, headers in (("2025", player_headers_2025), ("2026", player_headers_2026)):
        missing = required_player_fields - set(headers)
        if missing:
            raise RuntimeError(f"{label} player stats schema missing {sorted(missing)}")
    required_roster_fields = {
        "season", "week", "game_type", "team", "position", "status",
        "status_description_abbr", "gsis_id", "full_name",
    }
    missing_roster = required_roster_fields - set(roster_headers)
    if missing_roster:
        raise RuntimeError(f"weekly roster schema missing {sorted(missing_roster)}")
    required_injury_fields = {
        "season", "week", "gsis_id", "date_modified", "report_status",
    }
    missing_injury = required_injury_fields - set(injury_headers)
    if missing_injury:
        raise RuntimeError(f"injury report schema missing {sorted(missing_injury)}")

    required_team_fields = {
        "game_id", "season", "week", "season_type", "team", "def_sacks",
        "def_interceptions", "fumble_recovery_opp", "def_safeties", "def_punt_blocks",
        "def_pat_blocks", "def_fg_blocks", "def_tds", "special_teams_tds", "def_2pt_made",
    }
    for label, headers in (("2025", team_headers_2025), ("2026", team_headers_2026)):
        missing = required_team_fields - set(headers)
        if missing:
            raise RuntimeError(f"{label} team stats schema missing {sorted(missing)}")

    long_2025 = load_long_td_counts(downloaded["pbp_2025"], 2025)
    long_2026 = load_long_td_counts(downloaded["pbp_2026"], 2026)
    player_2025, defense_2025 = season_scores(
        player_rows_2025, team_rows_2025, games_by_id, long_2025, 2025
    )

    rookie_year = {}
    for row in players_rows:
        player_id = str(row.get("gsis_id") or "").strip()
        if not player_id:
            continue
        raw = row.get("rookie_season") or row.get("draft_year") or row.get("rookie_year")
        try:
            rookie_year[player_id] = int(raw)
        except (TypeError, ValueError):
            continue

    player_position = {}
    for row in player_rows_2025:
        player_id = str(row.get("player_id") or "").strip()
        position = POSITION_MAP.get(str(row.get("position") or "").upper(), str(row.get("position") or "").upper())
        if player_id and position in SKILL_POSITIONS:
            player_position[player_id] = position

    player_means = {pid: mean(values) for pid, values in player_2025.items() if values}
    position_groups: dict[str, list[float]] = defaultdict(list)
    rookie_groups: dict[str, list[float]] = defaultdict(list)
    for player_id, average in player_means.items():
        position = player_position.get(player_id)
        appearances = len(player_2025.get(player_id, ()))
        if position and appearances >= 4:
            position_groups[position].append(average)
            if rookie_year.get(player_id) == 2025:
                rookie_groups[position].append(average)
    position_prior = {pos: mean(values) for pos, values in position_groups.items() if values}
    rookie_prior = {
        pos: mean(values) for pos, values in rookie_groups.items() if values
    }
    defense_prior = {
        team: mean(values) for team, values in defense_2025.items() if values
    }
    league_defense_prior = mean([value for values in defense_2025.values() for value in values]) if defense_2025 else 0.0

    # Keep only complete regular-season weeks: no partial week can be mistaken for a final test.
    games_2026 = [
        row for row in games_rows
        if int(row.get("season") or 0) == 2026
        and str(row.get("game_type") or "").upper() == "REG"
    ]
    games_by_week: dict[int, list[dict]] = defaultdict(list)
    for game in games_2026:
        games_by_week[int(game.get("week") or 0)].append(game)
    completed_weeks = sorted(
        week for week, rows in games_by_week.items()
        if rows and all(completed(row) for row in rows)
    )
    if not completed_weeks:
        raise RuntimeError("no fully completed 2026 regular-season weeks found")

    player_actuals_by_week: dict[int, dict[str, tuple[str, float, datetime, str]]] = defaultdict(dict)
    for row in player_rows_2026:
        if int(row.get("season") or 0) != 2026 or str(row.get("season_type") or "") != "REG":
            continue
        week = int(row.get("week") or 0)
        if week not in completed_weeks:
            continue
        player_id = str(row.get("player_id") or "").strip()
        position = POSITION_MAP.get(str(row.get("position") or "").upper(), str(row.get("position") or "").upper())
        if not player_id or position not in SKILL_POSITIONS:
            continue
        game_id = str(row.get("game_id") or "")
        game = games_by_id.get(game_id)
        if not game or not completed(game):
            continue
        kickoff = kickoff_for(game)
        _, points = player_points(row, long_2026, week)
        player_actuals_by_week[week][player_id] = (
            position, points, kickoff + timedelta(hours=6),
            "nflverse:stats_player_week;finality=kickoff+6h-estimated",
        )

    defense_actuals_by_week: dict[int, dict[str, tuple[float, datetime]]] = defaultdict(dict)
    for row in team_rows_2026:
        if int(row.get("season") or 0) != 2026 or str(row.get("season_type") or "") != "REG":
            continue
        week = int(row.get("week") or 0)
        if week not in completed_weeks:
            continue
        game = games_by_id.get(str(row.get("game_id") or ""))
        if not game or not completed(game):
            continue
        team = str(row.get("team") or "").upper()
        if team == str(game.get("home_team") or "").upper():
            allowed = number(game, "away_score")
        elif team == str(game.get("away_team") or "").upper():
            allowed = number(game, "home_score")
        else:
            continue
        kickoff = kickoff_for(game)
        defense_actuals_by_week[week][team] = (
            defense_points(row, allowed), kickoff + timedelta(hours=6)
        )
    for week in completed_weeks:
        expected_defenses = len(games_by_week[week]) * 2
        if len(defense_actuals_by_week[week]) != expected_defenses:
            raise RuntimeError(
                f"week {week} has {len(defense_actuals_by_week[week])} team-defense results; "
                f"expected {expected_defenses}"
            )

    injury_by_week: dict[int, dict[str, list[tuple[datetime, str]]]] = defaultdict(lambda: defaultdict(list))
    for row in injury_rows:
        try:
            if int(row.get("season") or 0) != 2026:
                continue
            week = int(row.get("week") or 0)
            player_id = str(row.get("gsis_id") or "").strip()
            raw_date = str(row.get("date_modified") or "").strip()
            if not player_id or not raw_date:
                continue
            modified = datetime.fromisoformat(raw_date.replace("Z", "+00:00"))
            if modified.tzinfo is None:
                modified = modified.replace(tzinfo=ZoneInfo("UTC"))
            status = str(row.get("report_status") or "").strip().casefold()
            injury_by_week[week][player_id].append((modified, status))
        except (TypeError, ValueError):
            continue

    actual_results = []
    for week in completed_weeks:
        for player_id, (position, points, finalized_at, source) in player_actuals_by_week[week].items():
            actual_results.append({
                "player_id": player_id, "position": position, "week": week,
                "actual_points": round(points, 4), "finalized_at": finalized_at.isoformat(),
                "source": source, "final": True,
            })
        for team, (points, finalized_at) in defense_actuals_by_week[week].items():
            actual_results.append({
                "player_id": f"DST:{team}", "position": "DEF", "week": week,
                "actual_points": round(points, 4), "finalized_at": finalized_at.isoformat(),
                "source": "nflverse:stats_team_week+games;finality=kickoff+6h-estimated",
                "final": True,
            })

    weeks_input = []
    eligible_counts = {}
    for week in completed_weeks:
        games = games_by_week[week]
        earliest_kickoff = min(kickoff_for(game) for game in games)
        issued_at = earliest_kickoff - timedelta(hours=24)
        team_game = {}
        for game in games:
            kickoff = kickoff_for(game).isoformat()
            team_game[str(game.get("home_team") or "").upper()] = kickoff
            team_game[str(game.get("away_team") or "").upper()] = kickoff

        candidates = {}
        excluded_injury = 0
        for row in roster_rows:
            try:
                if int(row.get("season") or 0) != 2026 or int(row.get("week") or 0) != week:
                    continue
            except (TypeError, ValueError):
                continue
            if str(row.get("game_type") or "REG").upper() != "REG":
                continue
            player_id = str(row.get("gsis_id") or "").strip()
            team = str(row.get("team") or "").upper()
            position = POSITION_MAP.get(str(row.get("position") or "").upper(), str(row.get("position") or "").upper())
            name = str(row.get("full_name") or "").strip()
            if not player_id or not name or position not in SKILL_POSITIONS or team not in team_game:
                continue
            status = str(row.get("status_description_abbr") or row.get("status") or "").strip().upper()
            if status in {"INA", "INACTIVE", "RES", "IR", "PUP", "NFI", "SUS", "CUT"}:
                continue
            eligible_injury_rows = [
                item for item in injury_by_week[week].get(player_id, ())
                if item[0].astimezone(ZoneInfo("UTC")) <= issued_at
            ]
            injury = max(eligible_injury_rows, key=lambda item: item[0]) if eligible_injury_rows else None
            if injury and injury[1] in {"out", "ir"}:
                excluded_injury += 1
                continue
            if player_id in candidates:
                # Ambiguous multiple-team weekly roster identity is quarantined.
                candidates.pop(player_id, None)
                continue
            average = player_means.get(player_id)
            if average is not None:
                n = len(player_2025.get(player_id, ()))
                pos_mean = position_prior.get(position, 0.0)
                prior = (n / (n + 4.0)) * average + (4.0 / (n + 4.0)) * pos_mean
            else:
                prior = rookie_prior.get(position, position_prior.get(position, 0.0))
            candidates[player_id] = {
                "player_id": player_id,
                "position": position,
                "name": name,
                "preseason_prior": round(float(prior), 4),
                "kickoff_at": team_game[team],
                "source_snapshot": "nflverse:roster_weekly_2026+2025_player_stats",
            }

        for game in games:
            for team in (str(game.get("home_team") or "").upper(), str(game.get("away_team") or "").upper()):
                if not team:
                    continue
                prior = defense_prior.get(team, league_defense_prior)
                candidates[f"DST:{team}"] = {
                    "player_id": f"DST:{team}", "position": "DEF",
                    "name": f"{team} Defense", "preseason_prior": round(float(prior), 4),
                    "kickoff_at": team_game[team],
                    "source_snapshot": "nflverse:stats_team_week_2025+games",
                }

        player_list = list(candidates.values())
        if not player_list:
            continue
        # An active weekly-roster player with no official player-stat row is assigned
        # zero for that completed game. Explicit game-day inactives were filtered above.
        actual_ids = player_actuals_by_week[week]
        for candidate in player_list:
            player_id = candidate["player_id"]
            if candidate["position"] == "DEF" or player_id in actual_ids:
                continue
            kickoff = datetime.fromisoformat(candidate["kickoff_at"])
            actual_results.append({
                "player_id": player_id,
                "position": candidate["position"],
                "week": week,
                "actual_points": 0.0,
                "finalized_at": (kickoff + timedelta(hours=6)).isoformat(),
                "source": "nflverse:weekly_roster_no_player_stats_row;zero_inferred",
                "final": True,
            })
        weeks_input.append({
            "week": week,
            "issued_at": issued_at.isoformat(),
            "players": player_list,
            "eligibility_source": "nflverse weekly roster snapshot; capture timestamp not published",
            "excluded_out_injury_reports_as_of_cutoff": excluded_injury,
        })
        eligible_counts[str(week)] = {
            "players": len(player_list),
            "excluded_out_injury_reports_as_of_cutoff": excluded_injury,
        }

    if not weeks_input:
        raise RuntimeError("no eligible weekly player pools could be constructed")

    return {
        "season": 2026,
        "scoring_format": SCORING_FORMAT,
        "weeks": weeks_input,
        "actual_results": actual_results,
        "data_manifest": manifest,
        "coverage": {
            "completed_weeks": [row["week"] for row in weeks_input],
            "eligible_pool_counts": eligible_counts,
            "actual_result_count": len(actual_results),
            "player_stat_rows_2026": len(player_rows_2026),
            "team_stat_rows_2026": len(team_rows_2026),
            "roster_rows_2026": len(roster_rows),
            "injury_rows_2026": len(injury_rows),
        },
        "methodology_notes": [
            "Week 1 priors use 2025 stats only; no 2026 performance enters preseason priors.",
            "Later-week projections may use only earlier-week results finalized before that week's issued_at cutoff.",
            "Pregame recommendation pool uses week-specific NFL roster snapshots; exact source capture timestamps are not published.",
            "Injury OUT/IR exclusions use date_modified only when it precedes the weekly cutoff.",
            "40+ passing, rushing and receiving touchdown bonuses are derived from play-by-play.",
            "K and DEF scoring uses the Return of the Masters rules recovered from the league settings.",
            "nflverse does not publish per-row finalization timestamps; kickoff+6h is an explicit estimated finality time, not a verified feed publication timestamp.",
            "Only complete regular-season weeks are included; incomplete or future weeks are excluded.",
            "This tests a reproducible D.N.A. adaptive baseline, not the full production ensemble or Yahoo-specific matchup win-probability engine.",
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    payload = build()
    with open(args.output, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2)
    print(json.dumps(payload["coverage"], indent=2))
    print(f"source manifest contains {len(payload['data_manifest'])} verified datasets")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
