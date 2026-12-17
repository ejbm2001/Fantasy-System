import unittest

from dna.opponent_transaction_intelligence import (
    LeagueTransaction, PlayerAvailability, TeamTransactionLeg, TransactionPlayer,
    build_opponent_transaction_report,
)

AS_OF = "2026-12-17T20:00:00Z"


def player(pid, name, position="RB"):
    return TransactionPlayer(pid, name, position, "NFL")


def leg(team_id, name, adds=(), drops=()):
    return TeamTransactionLeg(team_id, name, tuple(adds), tuple(drops))


def event(txid="tx-1", *, kind="add", legs=None, status="verified", complete=True):
    return LeagueTransaction(
        txid, "league-1", kind, status, "2026-12-17T18:00:00Z",
        "2026-12-17T18:05:00Z", "Yahoo league transactions",
        tuple(legs if legs is not None else [leg("opp-1", "Opponent", [player("p-new", "New RB")])]),
        complete,
    )


class OpponentTransactionIntelligenceTests(unittest.TestCase):
    def test_opponent_adds_and_drops_are_summarized(self):
        report = build_opponent_transaction_report(
            (event(legs=[leg("opp-1", "Opponent", [player("p-add", "Add")], [player("p-drop", "Drop")])]),),
            (PlayerAvailability("p-drop", "league-1", "available", AS_OF),),
            league_id="league-1", user_team_id="user-team", as_of=AS_OF, history_complete=True,
        )
        opponent = report["opponent_activity"][0]
        self.assertEqual(opponent["adds"][0]["player_name"], "Add")
        self.assertEqual(opponent["drops"][0]["player_name"], "Drop")
        self.assertEqual(report["dropped_player_opportunities"][0]["response"], "evaluate_as_waiver_or_free_agent_target")
        self.assertEqual(report["assessment_status"], "ready_for_human_review")

    def test_user_team_activity_is_excluded_from_opponent_summary(self):
        report = build_opponent_transaction_report(
            (event(legs=[leg("user-team", "My Team", [player("mine", "Mine")]), leg("opp-1", "Opponent", [player("theirs", "Theirs")])]),),
            (), league_id="league-1", user_team_id="user-team", as_of=AS_OF,
        )
        self.assertEqual([x["team_id"] for x in report["opponent_activity"]], ["opp-1"])

    def test_historical_drop_is_not_assumed_available(self):
        report = build_opponent_transaction_report(
            (event(kind="drop", legs=[leg("opp-1", "Opponent", drops=[player("p-drop", "Drop")])]),),
            (), league_id="league-1", user_team_id="user-team", as_of=AS_OF,
        )
        self.assertEqual(report["dropped_player_opportunities"], [])
        self.assertEqual(report["unresolved_dropped_players"][0]["reason"], "availability_unverified")

    def test_dropped_player_now_rostered_is_not_recommended(self):
        report = build_opponent_transaction_report(
            (event(kind="drop", legs=[leg("opp-1", "Opponent", drops=[player("p-drop", "Drop")])]),),
            (PlayerAvailability("p-drop", "league-1", "rostered", AS_OF, "other-team"),),
            league_id="league-1", user_team_id="user-team", as_of=AS_OF,
        )
        self.assertEqual(report["dropped_player_opportunities"], [])
        self.assertEqual(report["unresolved_dropped_players"][0]["reason"], "player_is_now_rostered")

    def test_unknown_transaction_blocks_readiness(self):
        report = build_opponent_transaction_report(
            (event(status="unknown"),), (), league_id="league-1",
            user_team_id="user-team", as_of=AS_OF,
        )
        self.assertEqual(report["assessment_status"], "incomplete_evidence")

    def test_incomplete_trade_is_not_presented_as_complete(self):
        report = build_opponent_transaction_report(
            (event(kind="trade", legs=[leg("opp-1", "Opponent", [player("p1", "P1")])], complete=False),),
            (), league_id="league-1", user_team_id="user-team", as_of=AS_OF,
        )
        self.assertEqual(report["assessment_status"], "incomplete_evidence")
        self.assertEqual(report["incomplete_transaction_evidence_count"], 1)

    def test_wrong_league_is_rejected(self):
        with self.assertRaises(ValueError):
            build_opponent_transaction_report(
                (LeagueTransaction("tx", "other", "add", "verified", "2026-12-17T18:00:00Z",
                 "2026-12-17T18:05:00Z", "source", (leg("opp", "Opponent"),)),),
                (), league_id="league-1", user_team_id="user-team", as_of=AS_OF, history_complete=True,
            )

    def test_duplicate_transaction_ids_are_rejected(self):
        with self.assertRaises(ValueError):
            build_opponent_transaction_report(
                (event(), event()), (), league_id="league-1",
                user_team_id="user-team", as_of=AS_OF,
            )

    def test_future_event_is_rejected(self):
        future = LeagueTransaction("tx", "league-1", "add", "verified",
            "2026-12-18T18:00:00Z", "2026-12-18T18:05:00Z", "source",
            (leg("opp", "Opponent"),))
        with self.assertRaises(ValueError):
            build_opponent_transaction_report((future,), (), league_id="league-1",
                user_team_id="user-team", as_of=AS_OF)

    def test_availability_must_be_league_scoped(self):
        with self.assertRaises(ValueError):
            build_opponent_transaction_report(
                (event(kind="drop", legs=[leg("opp-1", "Opponent", drops=[player("p-drop", "Drop")])]),),
                (PlayerAvailability("p-drop", "league-2", "available", AS_OF),),
                league_id="league-1", user_team_id="user-team", as_of=AS_OF,
            )


if __name__ == "__main__":
    unittest.main()
