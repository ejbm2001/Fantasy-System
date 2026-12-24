import unittest
from datetime import datetime, timezone

from dna.models import EvidenceRecord, EvidenceStatus
from dna.team_motivation import assess_team_motivation
from dna.team_standings_feed import NFLTeamStanding

NOW = datetime(2026, 12, 19, 12, tzinfo=timezone.utc)


def standing(team, *, clinched=None, eliminated=None):
    return NFLTeamStanding(
        team_id="1", team=team, team_name=team,
        conference="AFC", division="East", wins=11, losses=3, ties=0,
        win_pct=.786, points_for=400, points_against=300,
        playoff_seed=1, games_behind=0, streak="W3",
        clinched=clinched, eliminated=eliminated, retrieved_at=NOW,
        evidence=EvidenceRecord(
            evidence_id=f"e-{team}", status=EvidenceStatus.INFERRED,
            source="espn-public-nfl-standings", retrieved_at=NOW,
            statement="standings",
        ),
    )


class TeamMotivationTests(unittest.TestCase):
    def test_playoff_clinch_is_watch_not_a_rest_prediction(self):
        result = assess_team_motivation([standing("BUF", clinched=True)])[0]
        self.assertEqual(result.status, "playoffs_clinched")
        self.assertEqual(result.rest_or_role_change_watch, "monitor_seed_and_rest_news")
        self.assertIn("no player rest decision is inferred", result.reason)

    def test_explicit_elimination_is_role_change_watch_not_rest_certainty(self):
        result = assess_team_motivation([standing("MIA", eliminated=True)])[0]
        self.assertEqual(result.status, "eliminated")
        self.assertEqual(result.rest_or_role_change_watch, "monitor_for_role_changes")
        self.assertIn("does not prove starters", result.reason)

    def test_missing_markers_remain_unconfirmed(self):
        result = assess_team_motivation([standing("NYJ")])[0]
        self.assertEqual(result.status, "not_confirmed")
        self.assertEqual(result.rest_or_role_change_watch, "no_explicit_shutdown_signal")

    def test_conflicting_markers_are_held(self):
        result = assess_team_motivation([
            standing("NE", clinched=True, eliminated=True)
        ])[0]
        self.assertEqual(result.status, "conflicting_standings_markers")
        self.assertEqual(result.rest_or_role_change_watch, "hold")


if __name__ == "__main__":
    unittest.main()
