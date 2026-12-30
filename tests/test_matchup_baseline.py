import unittest
from datetime import datetime, timezone

from dna.matchup_baseline import (
    build_matchup_baselines, build_team_lineup_baselines,
)
from dna.yahoo_projection_baseline import YahooPlayerBaseline
from dna.yahoo_schedule import YahooMatchup, YahooScheduleResult
from dna.yahoo_truth import YahooRosterPlayer, YahooTeamRoster

NOW = datetime(2026, 12, 19, 12, tzinfo=timezone.utc)
LEAGUE = "470.l.131831"
T1 = f"{LEAGUE}.t.1"
T2 = f"{LEAGUE}.t.2"


def roster(team_key, players):
    return YahooTeamRoster(
        team_key=team_key,
        players=tuple(
            YahooRosterPlayer(
                player_key=key, full_name=name, primary_position="QB",
                eligible_positions=("QB",), selected_position=slot,
                status=None, nfl_team="BUF",
            )
            for key, name, slot in players
        ),
        retrieved_at=NOW, payload_sha256="a" * 64,
    )


def baseline(key, points, status="baseline_available"):
    return YahooPlayerBaseline(
        league_key=LEAGUE, player_key=key, sample_weeks=(12, 13, 14),
        sample_points=(points, points, points),
        average_points=points if status == "baseline_available" else None,
        standard_deviation=0 if status == "baseline_available" else None,
        recent_change=0 if status == "baseline_available" else None,
        sample_size=3 if status == "baseline_available" else 0,
        status=status, confidence="low" if status == "baseline_available" else "unknown",
    )


def schedule(matchups=None, complete=True):
    return YahooScheduleResult(
        matchups=tuple(matchups or (YahooMatchup(16, "m1", T1, T2),)),
        requested_team_keys=(T1, T2),
        teams_with_response=(T1, T2),
        missing_team_responses=() if complete else (T2,),
        unmatched_team_keys=() if complete else (T2,),
        conflicts=(),
    )


class MatchupBaselineTests(unittest.TestCase):
    def test_builds_current_lineup_baseline_and_never_claims_win_probability(self):
        rosters = (
            roster(T1, [("470.p.1", "Player One", "QB"), ("470.p.2", "Bench Two", "BN")]),
            roster(T2, [("470.p.3", "Player Three", "QB")]),
        )
        players = (
            baseline("470.p.1", 20), baseline("470.p.2", 30), baseline("470.p.3", 15)
        )
        teams = build_team_lineup_baselines(
            rosters, players, league_key=LEAGUE, week=16
        )
        self.assertEqual(teams[0].baseline_points, 20)
        self.assertEqual(teams[1].baseline_points, 15)
        result = build_matchup_baselines(
            schedule(), teams, league_key=LEAGUE, week=16
        )[0]
        self.assertTrue(result.complete)
        self.assertEqual(result.baseline_margin, 5)
        self.assertEqual(result.baseline_favored_team_key, T1)
        self.assertIsNone(result.win_probability)
        self.assertEqual(result.baseline_type, "rolling_actual_current_lineup")

    def test_missing_starter_baseline_blocks_matchup_margin(self):
        rosters = (
            roster(T1, [("470.p.1", "Player One", "QB")]),
            roster(T2, [("470.p.3", "Player Three", "QB")]),
        )
        players = (
            baseline("470.p.1", 0, "insufficient_history"),
            baseline("470.p.3", 15),
        )
        teams = build_team_lineup_baselines(
            rosters, players, league_key=LEAGUE, week=16
        )
        result = build_matchup_baselines(
            schedule(), teams, league_key=LEAGUE, week=16
        )[0]
        self.assertFalse(result.complete)
        self.assertIsNone(result.baseline_margin)

    def test_rejects_cross_league_rosters(self):
        other = roster("470.l.1308208.t.1", [("470.p.1", "Player One", "QB")])
        with self.assertRaisesRegex(ValueError, "exact Yahoo league"):
            build_team_lineup_baselines(
                [other], [baseline("470.p.1", 20)], league_key=LEAGUE, week=16
            )

    def test_rejects_incomplete_schedule(self):
        rosters = (
            roster(T1, [("470.p.1", "Player One", "QB")]),
            roster(T2, [("470.p.3", "Player Three", "QB")]),
        )
        teams = build_team_lineup_baselines(
            rosters, [baseline("470.p.1", 20), baseline("470.p.3", 15)],
            league_key=LEAGUE, week=16,
        )
        with self.assertRaisesRegex(ValueError, "complete Yahoo schedule"):
            build_matchup_baselines(
                schedule(complete=False), teams, league_key=LEAGUE, week=16
            )

    def test_rejects_missing_target_week_matchups(self):
        rosters = (
            roster(T1, [("470.p.1", "Player One", "QB")]),
            roster(T2, [("470.p.3", "Player Three", "QB")]),
        )
        teams = build_team_lineup_baselines(
            rosters, [baseline("470.p.1", 20), baseline("470.p.3", 15)],
            league_key=LEAGUE, week=16,
        )
        with self.assertRaisesRegex(ValueError, "target-week matchup coverage"):
            build_matchup_baselines(
                schedule([YahooMatchup(15, "m0", T1, T2)]),
                teams, league_key=LEAGUE, week=16,
            )

    def test_rejects_duplicate_baseline_identity(self):
        with self.assertRaisesRegex(ValueError, "duplicate player baseline"):
            build_team_lineup_baselines(
                [roster(T1, [("470.p.1", "Player One", "QB")])],
                [baseline("470.p.1", 20), baseline("470.p.1", 21)],
                league_key=LEAGUE, week=16,
            )


if __name__ == "__main__":
    unittest.main()
