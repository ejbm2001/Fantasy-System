import unittest

from dna.matchup_coverage import validate_matchup_coverage


def pair(home, away):
    return {"home": {"teamId": str(home)}, "away": {"teamId": str(away)}}


class MatchupCoverageTests(unittest.TestCase):
    def test_complete_six_pair_schedule(self):
        result = validate_matchup_coverage(range(1, 13), [
            pair(1, 2), pair(3, 4), pair(5, 6),
            pair(7, 8), pair(9, 10), pair(11, 12),
        ])
        self.assertTrue(result.complete)
        self.assertEqual(result.missing_team_ids, ())

    def test_missing_pair_fails_closed(self):
        result = validate_matchup_coverage(range(1, 13), [
            pair(1, 9), pair(3, 10), pair(4, 6), pair(7, 12),
        ])
        self.assertFalse(result.complete)
        self.assertEqual(result.missing_team_ids, ("2", "5", "8", "11"))

    def test_duplicate_team_and_unexpected_team_fail_closed(self):
        result = validate_matchup_coverage(range(1, 5), [
            pair(1, 2), pair(1, 3), pair(4, 9),
        ])
        self.assertFalse(result.complete)
        self.assertEqual(result.duplicate_team_ids, ("1",))
        self.assertIn(-1, result.malformed_matchup_indexes)

    def test_malformed_pair_fails_closed(self):
        result = validate_matchup_coverage(["1", "2"], [
            {"home": {"teamId": "1"}, "away": None},
        ])
        self.assertFalse(result.complete)
        self.assertEqual(result.malformed_matchup_indexes, (0,))


if __name__ == "__main__":
    unittest.main()
