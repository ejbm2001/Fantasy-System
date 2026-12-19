import unittest
from datetime import datetime, timezone

from dna.fantasy_scoring import score_player_game
from dna.models import EvidenceRecord, EvidenceStatus
from dna.player_stats_feed import PlayerUsageRecord
from dna.yahoo_truth import YahooLeagueTruth, YahooStatCategory

NOW = datetime(2026, 12, 19, 12, tzinfo=timezone.utc)


def league_truth(rules):
    categories = tuple(
        YahooStatCategory(
            stat_id=str(index), name=name, display_name=name,
            sort_order=index, position_types=("O",),
        )
        for index, (name, value) in enumerate(rules, start=1)
    )
    return YahooLeagueTruth(
        league_key="470.l.131831", week=16,
        team_keys=tuple(f"470.l.131831.t.{i}" for i in range(1, 13)),
        settings_verified=True, scoring_type="head", num_teams=12,
        roster_positions=(("QB", 1), ("RB", 2), ("WR", 2), ("TE", 1)),
        scoring_modifiers=tuple((str(index), str(value)) for index, (_, value) in enumerate(rules, start=1)),
        stat_categories=categories, standings=(), rosters=(),
        retrieved_at=NOW, payload_hashes=(),
    )


def player(**overrides):
    values = dict(
        player_id="p1", identity_verified=True, player_name="Example Player",
        position="QB", team="BUF", opponent="MIA", season=2026, week=15,
        season_type="REG", carries=5, targets=0, receptions=0,
        rushing_yards=40, receiving_yards=0, rushing_tds=1, receiving_tds=0,
        target_share=0, air_yards_share=0, wopr=0,
        retrieved_at=NOW,
        evidence=EvidenceRecord(
            evidence_id="e-p1", status=EvidenceStatus.INFERRED,
            source="player-stats", retrieved_at=NOW, statement="fixture",
        ),
        completions=20, attempts=30, passing_yards=250, passing_tds=2,
        interceptions=1, sacks=2, sack_fumbles_lost=0,
        rushing_fumbles_lost=0, receiving_fumbles_lost=0,
        passing_2pt_conversions=0, rushing_2pt_conversions=0,
        receiving_2pt_conversions=0, special_teams_tds=0,
        fantasy_points=0, fantasy_points_ppr=0,
    )
    values.update(overrides)
    return PlayerUsageRecord(**values)


class YahooCustomScoringTests(unittest.TestCase):
    def test_calculates_supported_custom_offensive_scoring(self):
        league = league_truth([
            ("Passing Yards", .04), ("Passing Touchdowns", 6),
            ("Interceptions", -2), ("Rushing Yards", .1),
            ("Rushing Touchdowns", 6), ("Fumbles Lost", -2),
        ])
        result = score_player_game(player(), league)
        self.assertEqual(result.status, "complete")
        self.assertAlmostEqual(result.points, 30.0)
        self.assertEqual(result.missing_categories, ())
        self.assertEqual(result.unsupported_categories, ())

    def test_missing_required_stat_blocks_total_instead_of_partial_score(self):
        league = league_truth([("Passing Yards", .04), ("Passing Touchdowns", 6)])
        result = score_player_game(player(passing_tds=None), league)
        self.assertEqual(result.status, "incomplete")
        self.assertIsNone(result.points)
        self.assertEqual(result.missing_categories, ("Passing Touchdowns",))

    def test_unsupported_long_touchdown_bonus_blocks_total(self):
        league = league_truth([
            ("Passing Yards", .04), ("40+ Yard Passing TD", 2)
        ])
        result = score_player_game(player(), league)
        self.assertEqual(result.status, "incomplete")
        self.assertIsNone(result.points)
        self.assertEqual(result.unsupported_categories, ("40+ Yard Passing TD",))

    def test_offensive_player_does_not_apply_defense_only_stat_rules(self):
        league = league_truth([
            ("Passing Yards", .04), ("Defensive Sacks", 2)
        ])
        # The defensive category has a distinct position type and is not applied.
        categories = list(league.stat_categories)
        categories[1] = YahooStatCategory(
            stat_id=categories[1].stat_id, name=categories[1].name,
            display_name=categories[1].display_name, sort_order=2,
            position_types=("DT",),
        )
        league = YahooLeagueTruth(
            **{
                **league.__dict__,
                "stat_categories": tuple(categories),
            }
        )
        result = score_player_game(player(), league)
        self.assertEqual(result.status, "complete")
        self.assertAlmostEqual(result.points, 10.0)

    def test_league_scoring_settings_change_player_score(self):
        player_line = player()
        standard = score_player_game(
            player_line, league_truth([("Passing Yards", .04), ("Passing Touchdowns", 4)])
        )
        custom = score_player_game(
            player_line, league_truth([("Passing Yards", .05), ("Passing Touchdowns", 6)])
        )
        self.assertAlmostEqual(standard.points, 18.0)
        self.assertAlmostEqual(custom.points, 24.5)


if __name__ == "__main__":
    unittest.main()
