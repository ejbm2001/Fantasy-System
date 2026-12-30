"""Current-lineup rolling-score baselines for read-only matchup shadow reports."""
from collections.abc import Iterable
from __future__ import annotations

from dataclasses import dataclass

from .yahoo_projection_baseline import YahooPlayerBaseline
from .yahoo_schedule import YahooScheduleResult
from .yahoo_truth import YahooTeamRoster

INACTIVE_SLOTS = {"BN", "IR", "IR+", "NA", "RES", "PUP"}

@dataclass(frozen=True)
class TeamLineupBaseline:
    league_key: str
    team_key: str
    week: int
    active_player_keys: tuple[str, ...]
    missing_player_keys: tuple[str, ...]
    baseline_points: float | None
    complete: bool

@dataclass(frozen=True)
class MatchupBaseline:
    league_key: str
    matchup_id: str
    week: int
    home_team_key: str
    away_team_key: str
    home_baseline_points: float | None
    away_baseline_points: float | None
    baseline_margin: float | None
    baseline_favored_team_key: str | None
    complete: bool
    baseline_type: str = "rolling_actual_current_lineup"
    win_probability: None = None

def build_team_lineup_baselines(
    rosters: Iterable[YahooTeamRoster],
    player_baselines: Iterable[YahooPlayerBaseline],
    *,
    league_key: str,
    week: int,
) -> tuple[TeamLineupBaseline, ...]:
    if not league_key.strip() or week < 1:
        raise ValueError("league_key and week are required")
    roster_rows = tuple(rosters)
    if not roster_rows or any(
        not item.team_key.startswith(league_key + ".t.") for item in roster_rows
    ):
        raise ValueError("all rosters must belong to the exact Yahoo league")
    baseline_rows = tuple(player_baselines)
    baseline_map = {item.player_key: item for item in baseline_rows}
    if len(baseline_map) != len(baseline_rows):
        raise ValueError("duplicate player baseline identities")
    if any(item.league_key != league_key for item in baseline_map.values()):
        raise ValueError("player baselines contain another Yahoo league")
    output: list[TeamLineupBaseline] = []
    for roster in roster_rows:
        active = tuple(
            player for player in roster.players
            if player.selected_position.upper() not in INACTIVE_SLOTS
        )
        missing = tuple(
            player.player_key for player in active
            if player.player_key not in baseline_map
            or baseline_map[player.player_key].status != "baseline_available"
            or baseline_map[player.player_key].average_points is None
        )
        complete = bool(active) and not missing
        total = (
            sum(float(baseline_map[player.player_key].average_points) for player in active)
            if complete else None
        )
        output.append(TeamLineupBaseline(
            league_key=league_key, team_key=roster.team_key, week=week,
            active_player_keys=tuple(player.player_key for player in active),
            missing_player_keys=missing, baseline_points=total, complete=complete,
        ))
    return tuple(sorted(output, key=lambda item: item.team_key))

def build_matchup_baselines(
    schedule: YahooScheduleResult,
    team_baselines: Iterable[TeamLineupBaseline],
    *,
    league_key: str,
    week: int,
) -> tuple[MatchupBaseline, ...]:
    if not schedule.complete:
        raise ValueError("complete Yahoo schedule is required for matchup baselines")
    baseline_map = {item.team_key: item for item in team_baselines}
    if any(not key.startswith(league_key + ".t.") for key in baseline_map):
        raise ValueError("team baseline contains another Yahoo league")
    target_matchups = tuple(item for item in schedule.matchups if item.week == week)
    expected_teams = set(schedule.requested_team_keys)
    if set(baseline_map) != expected_teams:
        raise ValueError("team lineup baseline coverage is incomplete")
    seen_teams: list[str] = [
        team_key for item in target_matchups
        for team_key in (item.home_team_key, item.away_team_key)
    ]
    if (
        not target_matchups
        or set(seen_teams) != expected_teams
        or len(seen_teams) != len(set(seen_teams))
    ):
        raise ValueError("target-week matchup coverage is incomplete")
    output: list[MatchupBaseline] = []
    for matchup in target_matchups:
        if not matchup.home_team_key.startswith(league_key + ".t.") or not matchup.away_team_key.startswith(league_key + ".t."):
            raise ValueError("matchup contains a team from another Yahoo league")
        home = baseline_map.get(matchup.home_team_key)
        away = baseline_map.get(matchup.away_team_key)
        complete = bool(home and away and home.complete and away.complete)
        home_points = home.baseline_points if home else None
        away_points = away.baseline_points if away else None
        margin = (
            home_points - away_points
            if complete and home_points is not None and away_points is not None else None
        )
        favored = (
            matchup.home_team_key if margin is not None and margin > 0
            else matchup.away_team_key if margin is not None and margin < 0
            else None
        )
        output.append(MatchupBaseline(
            league_key=league_key, matchup_id=matchup.matchup_id, week=week,
            home_team_key=matchup.home_team_key, away_team_key=matchup.away_team_key,
            home_baseline_points=home_points, away_baseline_points=away_points,
            baseline_margin=margin, baseline_favored_team_key=favored,
            complete=complete,
        ))
    return tuple(sorted(output, key=lambda item: item.matchup_id))
