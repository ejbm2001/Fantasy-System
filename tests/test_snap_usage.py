import unittest
from datetime import datetime, timezone

from dna.models import EvidenceRecord, EvidenceStatus
from dna.snap_counts_feed import SnapCountRecord
from dna.snap_usage import build_snap_usage_trends

NOW = datetime(2026, 12, 19, 12, tzinfo=timezone.utc)


def record(week, offense, *, defense=0.0, st=0.0, player="p1", team="BUF",
           position="WR", game_type="REG"):
    evidence = EvidenceRecord(
        evidence_id=f"e-{player}-{week}-{team}",
        status=EvidenceStatus.INFERRED,
        source="nflverse-pfr-snap-counts",
        retrieved_at=NOW,
        statement="Snap-count fixture.",
    )
    return SnapCountRecord(
        game_id=f"2026_{week:02d}_{team}_MIA",
        season=2026,
        game_type=game_type,
        week=week,
        player_name=player,
        pfr_player_id=player,
        position=position,
        team=team,
        opponent="MIA",
        offense_snaps=50,
        offense_pct=offense,
        defense_snaps=0,
        defense_pct=defense,
        special_teams_snaps=2,
        special_teams_pct=st,
        retrieved_at=NOW,
        evidence=evidence,
    )


class SnapUsageTrendTests(unittest.TestCase):
    def test_detects_increasing_offensive_role_across_last_three_appearances(self):
        trends = build_snap_usage_trends([
            record(1, .30), record(2, .48), record(3, .72), record(4, .90)
        ])
        self.assertEqual(len(trends), 1)
        trend = trends[0]
        self.assertEqual(trend.sample_weeks, (2, 3, 4))
        self.assertEqual(trend.sample_size, 3)
        self.assertAlmostEqual(trend.offense_pct_change, .42)
        self.assertEqual(trend.role_signal, "increasing")
        self.assertEqual(trend.evidence_status, EvidenceStatus.INFERRED)

    def test_does_not_convert_missing_appearances_to_zero(self):
        trends = build_snap_usage_trends([
            record(1, .80), record(4, .70)
        ])
        self.assertEqual(trends, ())

    def test_uses_defensive_share_for_defensive_players(self):
        trends = build_snap_usage_trends([
            record(1, .0, defense=.30, player="d1", position="LB"),
            record(2, .0, defense=.55, player="d1", position="LB"),
            record(3, .0, defense=.80, player="d1", position="LB"),
        ])
        self.assertEqual(trends[0].role_signal, "increasing")
        self.assertAlmostEqual(trends[0].defense_pct_change, .50)

    def test_does_not_mix_teams_or_seasons(self):
        trends = build_snap_usage_trends([
            record(1, .20, player="p1", team="BUF"),
            record(2, .30, player="p1", team="BUF"),
            record(3, .40, player="p1", team="BUF"),
            record(1, .80, player="p1", team="MIA"),
            record(2, .70, player="p1", team="MIA"),
        ])
        self.assertEqual(len(trends), 1)
        self.assertEqual(trends[0].team, "BUF")

    def test_duplicate_week_is_held_not_collapsed(self):
        trends = build_snap_usage_trends([
            record(1, .20), record(2, .30), record(2, .40)
        ])
        self.assertEqual(trends, ())


    def test_never_joins_unresolved_player_identity(self):
        unresolved = [
            SnapCountRecord(
                game_id=f"g{week}", season=2026, game_type="REG", week=week,
                player_name="Unresolved", pfr_player_id="unresolved:abc",
                position="WR", team="BUF", opponent="MIA", offense_snaps=40,
                offense_pct=.8, defense_snaps=0, defense_pct=0,
                special_teams_snaps=0, special_teams_pct=0, retrieved_at=NOW,
                evidence=EvidenceRecord(
                    evidence_id=f"u{week}", status=EvidenceStatus.INFERRED,
                    source="snap", retrieved_at=NOW, statement="unresolved"
                ),
                identity_verified=False,
            )
            for week in (1, 2, 3)
        ]
        self.assertEqual(build_snap_usage_trends(unresolved), ())

    def test_requires_minimum_sample_size(self):
        with self.assertRaisesRegex(ValueError, "at least two"):
            build_snap_usage_trends([], min_appearances=1)


if __name__ == "__main__":
    unittest.main()
