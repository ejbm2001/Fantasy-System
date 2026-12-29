import unittest
from datetime import datetime, timezone

from dna.models import EvidenceStatus
from dna.rookie_opportunity import (
    RookieProfile, RookieRoleSignal, RookieUsageObservation,
    assess_eliminated_team_rookies,
)
from dna.team_standings_feed import NFLTeamStanding

NOW = datetime(2026, 12, 19, 12, tzinfo=timezone.utc)


def standing(team="CAR", eliminated=True, clinched=False):
    return NFLTeamStanding(
        team_id="1", team=team, team_name=team, conference="NFC",
        division="South", wins=4, losses=10, ties=0, win_pct=0.286,
        points_for=250, points_against=350, playoff_seed=None,
        games_behind=None, streak=None, clinched=clinched,
        eliminated=eliminated, retrieved_at=NOW,
        evidence=__import__("dna.models", fromlist=["EvidenceRecord"]).EvidenceRecord(
            evidence_id="standings-"+team, status=EvidenceStatus.INFERRED,
            source="test-standings", retrieved_at=NOW,
            statement="Synthetic standings fixture",
        ),
    )


def rookie(player_id="p1", team="CAR", grade=88, pick=20):
    return RookieProfile(
        player_id=player_id, player_name="Test Rookie", team=team,
        position="WR", rookie_season=2026, draft_pick=pick,
        pre_draft_grade=grade, source="test-rookie-catalog",
        retrieved_at=NOW, source_url="https://example.test/rookies",
    )


def usage(week, snap, routes, targets):
    return RookieUsageObservation(
        player_id="p1", team="CAR", season=2026, week=week,
        snap_share=snap, routes=routes, targets=targets,
        source="test-usage", observed_at=NOW, retrieved_at=NOW,
        source_url="https://example.test/usage",
        evidence_status=EvidenceStatus.VERIFIED,
    )


class EliminatedRookieOpportunityTests(unittest.TestCase):
    def test_high_rated_rookie_with_rising_usage_becomes_priority_watch(self):
        result = assess_eliminated_team_rookies(
            [standing()], [rookie()], [usage(14, .25, 8, 2), usage(15, .65, 24, 7)],
            season=2026,
        )
        self.assertEqual(len(result), 1)
        item = result[0]
        self.assertEqual(item.status, "priority_watch")
        self.assertEqual(item.role_trend, "increasing_observed_usage")
        self.assertAlmostEqual(item.snap_share_change, .40)
        self.assertEqual(item.targets_change, 5)
        self.assertEqual(item.confidence, "moderate")
        self.assertIn("test-usage", item.evidence_sources)

    def test_elimination_alone_does_not_upgrade_rookie(self):
        result = assess_eliminated_team_rookies(
            [standing()], [rookie()], [], season=2026,
        )
        self.assertEqual(result[0].status, "data_incomplete")
        self.assertEqual(result[0].fantasy_use,
                         "no recommendation until usage coverage improves")

    def test_coaching_signal_without_usage_is_watch_only(self):
        signal = RookieRoleSignal(
            player_id="p1", team="CAR", kind="coach_evaluation",
            statement="Coach says rookie will get extended evaluation",
            source="team-presser", observed_at=NOW, retrieved_at=NOW,
            source_url="https://example.test/coach",
        )
        result = assess_eliminated_team_rookies(
            [standing()], [rookie()], [], [signal], season=2026,
        )
        self.assertEqual(result[0].status, "monitor_for_confirmed_opportunity")
        self.assertEqual(result[0].fantasy_use,
                         "watchlist only until usage confirms the role")

    def test_non_eliminated_or_unknown_team_is_not_activated(self):
        result = assess_eliminated_team_rookies(
            [standing(eliminated=False)], [rookie()], [], season=2026,
        )
        self.assertEqual(result, ())

    def test_conflicting_playoff_markers_are_held(self):
        result = assess_eliminated_team_rookies(
            [standing(eliminated=True, clinched=True)], [rookie()], [], season=2026,
        )
        self.assertEqual(result, ())

    def test_low_rated_late_pick_is_not_included(self):
        result = assess_eliminated_team_rookies(
            [standing()], [rookie(grade=70, pick=180)], [], season=2026,
        )
        self.assertEqual(result, ())

    def test_duplicate_usage_week_is_held(self):
        result = assess_eliminated_team_rookies(
            [standing()], [rookie()],
            [usage(14, .2, 8, 2), usage(14, .7, 20, 6)], season=2026,
        )
        self.assertEqual(result[0].role_trend, "insufficient_usage_evidence")

    def test_rejects_naive_timestamps_and_invalid_grade(self):
        with self.assertRaisesRegex(ValueError, "timezone-aware"):
            RookieProfile("p", "R", "CAR", "WR", 2026, 20, 88, "src",
                          datetime(2026, 12, 19))
        with self.assertRaisesRegex(ValueError, "between 0 and 100"):
            rookie(grade=101)


if __name__ == "__main__":
    unittest.main()
