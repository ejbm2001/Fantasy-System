"""Tests for multi-hop injury and role-change impact propagation."""

import unittest
from datetime import datetime, timezone

from dna.impact_graph import PlayerImpactEdge, propagate_player_impacts
from dna.models import EventKind, EvidenceRecord, EvidenceStatus, NFLSignal


class ImpactGraphTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 15, 20, 0, tzinfo=timezone.utc)
        self.evidence = {
            key: EvidenceRecord(
                key, status, source, self.now, statement
            )
            for key, status, source, statement in [
                ("injury", EvidenceStatus.VERIFIED, "official report",
                 "Starting quarterback is inactive."),
                ("backup-qb", EvidenceStatus.INFERRED, "depth chart",
                 "Backup quarterback is expected to start."),
                ("receiver", EvidenceStatus.INFERRED, "usage analysis",
                 "Backup quarterback change may alter receiver target distribution."),
                ("opponent-d", EvidenceStatus.INFERRED, "matchup analysis",
                 "Opponent defense may benefit from changed passing efficiency."),
            ]
        }
        self.signal = NFLSignal(
            "injury-1", EventKind.INJURY, "Starting QB", "Example Team",
            self.now, ("injury",),
        )

    def test_finds_direct_and_cascading_beneficiaries(self):
        edges = [
            PlayerImpactEdge(
                "Starting QB", "Example Team", "Backup QB", "Example Team",
                "replacement_starter", "Backup quarterback may start.",
                ("backup-qb",),
            ),
            PlayerImpactEdge(
                "Backup QB", "Example Team", "Starting WR", "Example Team",
                "receiver_role_effect", "Receiver target distribution may change.",
                ("receiver",),
            ),
        ]
        result = propagate_player_impacts(self.signal, edges, self.evidence)
        self.assertEqual([item.player_name for item in result],
                         ["Backup QB", "Starting WR"])
        self.assertIn("receiver_role_effect", result[1].relationship)
        self.assertEqual(result[1].conclusion_status, EvidenceStatus.INFERRED)
        self.assertEqual(
            {item.evidence_id for item in result[1].evidence},
            {"injury", "backup-qb", "receiver"},
        )

    def test_cycle_does_not_repeat_trigger_or_loop_forever(self):
        edges = [
            PlayerImpactEdge(
                "Starting QB", "Example Team", "Backup QB", "Example Team",
                "replacement", "Potential starter.", ("backup-qb",),
            ),
            PlayerImpactEdge(
                "Backup QB", "Example Team", "Starting QB", "Example Team",
                "reverse", "Cycle edge.", ("receiver",),
            ),
        ]
        result = propagate_player_impacts(self.signal, edges, self.evidence)
        self.assertEqual([item.player_name for item in result], ["Backup QB"])

    def test_depth_limit_is_enforced(self):
        edges = [
            PlayerImpactEdge("Starting QB", "Example Team", "Backup QB",
                             "Example Team", "replacement", "First hop.", ("backup-qb",)),
            PlayerImpactEdge("Backup QB", "Example Team", "Starting WR",
                             "Example Team", "role_change", "Second hop.", ("receiver",)),
        ]
        result = propagate_player_impacts(
            self.signal, edges, self.evidence, max_depth=1
        )
        self.assertEqual([item.player_name for item in result], ["Backup QB"])

    def test_missing_path_evidence_fails_closed(self):
        edges = [
            PlayerImpactEdge("Starting QB", "Example Team", "Backup QB",
                             "Example Team", "replacement", "Unsupported path.",
                             ("not-in-evidence-store",)),
        ]
        with self.assertRaisesRegex(ValueError, "missing evidence records"):
            propagate_player_impacts(self.signal, edges, self.evidence)

    def test_invalid_depth_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "max_depth"):
            propagate_player_impacts(self.signal, [], self.evidence, max_depth=0)


if __name__ == "__main__":
    unittest.main()
