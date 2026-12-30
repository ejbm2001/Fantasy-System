import unittest
from dna.waiver_priority import LeagueWaiverSnapshot, WaiverCandidate, WeeklyProjection, build_weekly_waiver_priority_report

AS_OF = "2026-12-17T18:00:00Z"

def projection(player_id, league="league-a", scoring="ppr-v1", status="validated"):
    return WeeklyProjection(f"proj-{player_id}", player_id, league, scoring, 14.5, 8.0, 21.0, "dna-weekly-0.1", "2026-12-17T17:00:00Z", "snapshot-1", 0.76, status)

def candidate(i, score, proj=True, positions=("RB",), availability="available"):
    return WaiverCandidate(f"p{i}", f"Player {i}", positions, availability, score, "Role and matchup create an evidence-backed opportunity.", "Expected expanded workload.", "Workload not yet secure.", "both", projection(f"p{i}") if proj else None)

def snapshot(candidates=None, complete=True):
    return LeagueWaiverSnapshot("league-a", "ppr-v1", AS_OF, "Week 16", ("RB", "WR"), complete, tuple(candidates if candidates is not None else [candidate(i, 100-i) for i in range(7)]))

class WaiverPriorityTests(unittest.TestCase):
    def test_ranks_top_five_and_shows_validated_projection(self):
        report = build_weekly_waiver_priority_report(snapshot())
        rb = report["positions"]["RB"]["ranked_adds"]
        self.assertEqual(len(rb), 5)
        self.assertEqual([x["player_id"] for x in rb], ["p0", "p1", "p2", "p3", "p4"])
        self.assertEqual(rb[0]["projected_points"], 14.5)
        self.assertEqual(report["report_status"], "incomplete_evidence")

    def test_incomplete_player_pool_never_claims_top_five_complete(self):
        report = build_weekly_waiver_priority_report(snapshot(complete=False))
        self.assertEqual(report["report_status"], "incomplete_evidence")
        self.assertIn("available_player_pool_incomplete", report["positions"]["RB"]["gaps"])

    def test_unavailable_and_unknown_players_are_excluded(self):
        report = build_weekly_waiver_priority_report(snapshot([candidate(1, 99, availability="taken"), candidate(2, 98, availability="unknown")]))
        self.assertEqual(report["positions"]["RB"]["returned_count"], 0)

    def test_missing_projection_is_not_fabricated(self):
        report = build_weekly_waiver_priority_report(snapshot([candidate(1, 99, proj=False)]))
        item = report["positions"]["RB"]["ranked_adds"][0]
        self.assertIsNone(item["projected_points"])
        self.assertEqual(item["projection_gap"], "validated_projection_unavailable")

    def test_wrong_league_projection_is_rejected(self):
        bad = candidate(1, 99)
        bad = WaiverCandidate(**{**bad.__dict__, "projection": projection("p1", league="league-b")})
        with self.assertRaises(ValueError):
            build_weekly_waiver_priority_report(snapshot([bad]))

    def test_wrong_scoring_configuration_is_rejected(self):
        bad = candidate(1, 99)
        bad = WaiverCandidate(**{**bad.__dict__, "projection": projection("p1", scoring="standard")})
        with self.assertRaises(ValueError):
            build_weekly_waiver_priority_report(snapshot([bad]))

    def test_projection_range_must_contain_estimate(self):
        bad = candidate(1, 99)
        bad = WaiverCandidate(**{**bad.__dict__, "projection": WeeklyProjection(**{**bad.projection.__dict__, "lower_bound": 15.0})})
        with self.assertRaises(ValueError):
            build_weekly_waiver_priority_report(snapshot([bad]))

    def test_fewer_than_five_is_reported_not_filled_with_fake_names(self):
        report = build_weekly_waiver_priority_report(snapshot([candidate(1, 99)]))
        self.assertEqual(report["positions"]["RB"]["returned_count"], 1)
        self.assertIn("fewer_than_requested_number_of_available_players", report["positions"]["RB"]["gaps"])

    def test_duplicate_player_snapshot_rejected(self):
        with self.assertRaises(ValueError):
            build_weekly_waiver_priority_report(snapshot([candidate(1, 99), candidate(1, 90)]))

if __name__ == "__main__":
    unittest.main()
