import unittest
from datetime import datetime, timezone
from types import SimpleNamespace

from dna.market_feed import MarketFeedResult
from dna.models import EvidenceRecord, EvidenceStatus
from dna.shadow_sources import (
    snapshot_from_contracts,
    snapshot_from_injuries,
    snapshot_from_markets,
    snapshot_from_snap_counts,
    snapshot_from_usage,
    snapshot_from_team_standings,
    snapshot_from_transactions,
    snapshot_from_weather,
)
from dna.snap_counts_feed import SnapCountRecord, SnapCountsResult
from dna.player_stats_feed import PlayerStatsResult
from dna.transaction_feed import TransactionFeedResult
from dna.team_standings_feed import TeamStandingsResult

NOW = datetime(2026, 12, 19, 12, tzinfo=timezone.utc)


def evidence(name):
    return EvidenceRecord(
        evidence_id=name,
        status=EvidenceStatus.INFERRED,
        source=name,
        retrieved_at=NOW,
        statement="fixture evidence",
    )


def snap_record():
    return SnapCountRecord(
        game_id="2026_15_BUF_MIA", season=2026, game_type="REG", week=15,
        player_name="Example", pfr_player_id="ExamPl00", position="WR",
        team="BUF", opponent="MIA", offense_snaps=50, offense_pct=.8,
        defense_snaps=0, defense_pct=0, special_teams_snaps=2,
        special_teams_pct=.1, retrieved_at=NOW, evidence=evidence("snap"),
    )


class ShadowSourceSnapshotTests(unittest.TestCase):
    def test_snap_counts_incomplete_rows_do_not_satisfy_usage_gate(self):
        complete = SnapCountsResult(2026, (snap_record(),), NOW, ())
        partial = SnapCountsResult(2026, (snap_record(),), NOW, ("bad row",))
        self.assertTrue(snapshot_from_snap_counts(complete).complete)
        self.assertFalse(snapshot_from_snap_counts(partial).complete)


    def test_usage_snapshot_requires_both_snap_and_player_stats_feeds(self):
        snap = SnapCountsResult(2026, (snap_record(),), NOW, ())
        stats = PlayerStatsResult(
            season=2026,
            records=(SimpleNamespace(evidence=evidence("player-stats")),),
            retrieved_at=NOW,
            rejected_rows=(),
        )
        combined = snapshot_from_usage(snap, stats)
        self.assertTrue(combined.complete)
        self.assertEqual(combined.source_key, "usage")
        partial_stats = PlayerStatsResult(
            season=2026, records=stats.records, retrieved_at=NOW,
            rejected_rows=("bad row",),
        )
        self.assertFalse(snapshot_from_usage(snap, partial_stats).complete)

    def test_transaction_and_market_snapshots_preserve_completeness(self):
        tx = TransactionFeedResult(
            transactions=(SimpleNamespace(evidence=evidence("tx")),),
            reported_count=1, complete=True, duplicates_ignored=0, rejected=(),
            retrieved_at=NOW, pages_retrieved=1, page_count=1,
        )
        market = MarketFeedResult(
            season=2026, week=16, events_seen=1,
            lines=(SimpleNamespace(evidence=evidence("market")),),
            events_without_odds=(), rejected=(), retrieved_at=NOW,
        )
        self.assertTrue(snapshot_from_transactions(tx).complete)
        self.assertTrue(snapshot_from_markets(market).complete)
        self.assertEqual(snapshot_from_markets(market).evidence_status, EvidenceStatus.INFERRED)

    def test_injury_and_contract_snapshots_retain_inferred_provenance(self):
        injury = snapshot_from_injuries(
            (SimpleNamespace(evidence=evidence("injury")),),
            retrieved_at=NOW, complete=True,
        )
        contract = snapshot_from_contracts(
            (SimpleNamespace(evidence=evidence("contract")),),
            retrieved_at=NOW, complete=True,
        )
        self.assertEqual(injury.source_key, "injuries")
        self.assertEqual(contract.source_key, "contracts")
        self.assertEqual(injury.evidence_status, EvidenceStatus.INFERRED)


    def test_team_standings_snapshot_is_a_required_team_context_source(self):
        standings = TeamStandingsResult(
            season=2026,
            teams=(SimpleNamespace(team="BUF", evidence=evidence("standing")),),
            retrieved_at=NOW, expected_team_count=1, rejected_rows=(),
        )
        snapshot = snapshot_from_team_standings(standings)
        self.assertEqual(snapshot.source_key, "team_context")
        self.assertTrue(snapshot.complete)
        self.assertEqual(snapshot.evidence_status, EvidenceStatus.INFERRED)

    def test_weather_snapshot_requires_all_expected_games(self):
        forecast = SimpleNamespace(retrieved_at=NOW, evidence=evidence("weather"))
        complete = snapshot_from_weather((forecast, forecast), expected_games=2, retrieved_at=NOW)
        partial = snapshot_from_weather((forecast,), expected_games=2, retrieved_at=NOW)
        self.assertTrue(complete.complete)
        self.assertFalse(partial.complete)

    def test_empty_weather_snapshot_is_explicitly_incomplete(self):
        empty = snapshot_from_weather((), expected_games=1, retrieved_at=NOW)
        self.assertEqual(empty.record_count, 0)
        self.assertFalse(empty.complete)
        self.assertEqual(empty.evidence_status, EvidenceStatus.UNKNOWN)


if __name__ == "__main__":
    unittest.main()
