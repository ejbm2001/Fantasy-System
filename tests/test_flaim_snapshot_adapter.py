import unittest

from dna.flaim_snapshot_adapter import normalize_flaim_opponent_snapshot

AS_OF = "2026-12-17T20:00:00Z"
TS = 1797537000000


def tx_snapshot(*, truncated=False, league_id="league-1"):
    return {
        "success": True,
        "data": {
            "league_id": league_id,
            "source": "mTransactions2",
            "possibly_truncated": truncated,
            "transactions": [{
                "transaction_id": "tx-1",
                "type": "add",
                "status": "complete",
                "timestamp": TS,
                "team_ids": ["opp-1"],
                "players_added": [{"id": "new-rb", "name": "New RB", "position": "RB", "team": "NFL"}],
                "players_dropped": [{"id": "dropped-te", "name": "Dropped TE", "position": "TE", "team": "NFL"}],
            }],
        },
    }


def roster_snapshot(*, complete=True, league_id="league-1"):
    return {
        "success": True,
        "data": {
            "leagueId": league_id,
            "complete": complete,
            "missingTeams": [] if complete else [{"teamId": "missing", "reason": "error"}],
            "teams": [
                {"teamId": "user", "teamName": "My Team", "players": [{"playerId": "my-player", "name": "My Player"}]},
                {"teamId": "opp-1", "teamName": "Opponent", "players": [{"playerId": "new-rb", "name": "New RB"}]},
            ],
        },
    }


class FlaimSnapshotAdapterTests(unittest.TestCase):
    def test_normalizes_events_and_confirms_dropped_player_available_only_with_complete_rosters(self):
        result = normalize_flaim_opponent_snapshot(
            tx_snapshot(), roster_snapshot(), league_id="league-1",
            user_team_id="user", retrieved_at=AS_OF, history_window_complete=True,
        )
        self.assertEqual(len(result["transactions"]), 1)
        self.assertEqual(result["transactions"][0].team_legs[0].players_added[0].player_name, "New RB")
        availability = {x.player_id: x.status for x in result["availability"]}
        self.assertEqual(availability["dropped-te"], "available")
        self.assertTrue(result["roster_snapshot_complete"])
        self.assertTrue(result["transaction_history_complete"])
        self.assertEqual(result["as_of"], "2026-12-17T20:00:00+00:00")

    def test_incomplete_rosters_leave_absent_dropped_player_unknown(self):
        result = normalize_flaim_opponent_snapshot(
            tx_snapshot(), roster_snapshot(complete=False), league_id="league-1",
            user_team_id="user", retrieved_at=AS_OF, history_window_complete=True,
        )
        availability = {x.player_id: x.status for x in result["availability"]}
        self.assertEqual(availability["dropped-te"], "unknown")
        self.assertFalse(result["roster_snapshot_complete"])

    def test_truncated_transaction_window_never_claims_complete_history(self):
        result = normalize_flaim_opponent_snapshot(
            tx_snapshot(truncated=True), roster_snapshot(), league_id="league-1",
            user_team_id="user", retrieved_at=AS_OF, history_window_complete=True,
        )
        self.assertFalse(result["transaction_history_complete"])

    def test_league_identity_mismatch_is_rejected(self):
        with self.assertRaises(ValueError):
            normalize_flaim_opponent_snapshot(
                tx_snapshot(league_id="league-2"), roster_snapshot(),
                league_id="league-1", user_team_id="user", retrieved_at=AS_OF,
            )

    def test_timezone_is_required(self):
        with self.assertRaises(ValueError):
            normalize_flaim_opponent_snapshot(
                tx_snapshot(), roster_snapshot(), league_id="league-1",
                user_team_id="user", retrieved_at="2026-12-17T20:00:00",
            )


if __name__ == "__main__":
    unittest.main()
