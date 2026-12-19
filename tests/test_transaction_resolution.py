import unittest
from datetime import datetime, timezone

from dna.models import EvidenceRecord, EvidenceStatus, EventKind
from dna.transaction_feed import NFLTransaction
from dna.transaction_resolution import resolve_transaction_for_league
from dna.yahoo_truth import YahooRosterPlayer, YahooTeamRoster

NOW = datetime(2026, 12, 19, 12, tzinfo=timezone.utc)
LEAGUE = "470.l.131831"


def roster(team_id, players):
    return YahooTeamRoster(
        team_key=f"{LEAGUE}.t.{team_id}",
        players=tuple(
            YahooRosterPlayer(
                player_key=key, full_name=name, primary_position=position,
                eligible_positions=(position,), selected_position="BN", status=None,
            )
            for key, name, position in players
        ),
        retrieved_at=NOW, payload_sha256="a" * 64,
    )


def transaction(description):
    return NFLTransaction(
        record_id="espn-tx-abc123", occurred_at=NOW, retrieved_at=NOW,
        description=description, team="BUF", transaction_type="signing",
        description_missing=not bool(description),
        evidence=EvidenceRecord(
            evidence_id="e-tx", status=EvidenceStatus.INFERRED,
            source="espn-public-nfl-transactions", retrieved_at=NOW,
            statement="transaction evidence", source_url="https://example.invalid",
        ),
    )


class TransactionResolutionTests(unittest.TestCase):
    def test_resolves_only_one_exact_rostered_player_name(self):
        rosters = (
            roster(1, [("p1", "James Cook", "RB")]),
            roster(2, [("p2", "Josh Allen", "QB")]),
        )
        result = resolve_transaction_for_league(
            transaction("Buffalo Bills signed RB James Cook to a contract."),
            league_key=LEAGUE, rosters=rosters,
        )
        self.assertEqual(result.status, "resolved")
        self.assertEqual(result.player_key, "p1")
        self.assertEqual(result.player_name, "James Cook")
        self.assertEqual(result.update.kind, EventKind.TRANSACTION)
        self.assertEqual(result.update.status, EvidenceStatus.INFERRED)

    def test_holds_when_multiple_rostered_players_match_description(self):
        rosters = (
            roster(1, [("p1", "James Cook", "RB")]),
            roster(2, [("p2", "Josh Allen", "QB")]),
        )
        result = resolve_transaction_for_league(
            transaction("James Cook and Josh Allen were involved in a transaction."),
            league_key=LEAGUE, rosters=rosters,
        )
        self.assertEqual(result.status, "ambiguous")
        self.assertEqual(result.candidate_count, 2)
        self.assertIsNone(result.update)

    def test_holds_when_no_rostered_player_matches(self):
        result = resolve_transaction_for_league(
            transaction("Buffalo signed a player to its practice squad."),
            league_key=LEAGUE,
            rosters=(roster(1, [("p1", "James Cook", "RB")]),),
        )
        self.assertEqual(result.status, "unmatched")
        self.assertIsNone(result.update)

    def test_blank_description_is_unmatched(self):
        result = resolve_transaction_for_league(
            transaction(""), league_key=LEAGUE,
            rosters=(roster(1, [("p1", "James Cook", "RB")]),),
        )
        self.assertEqual(result.status, "unmatched")

    def test_rejects_cross_league_roster_mixing(self):
        other = YahooTeamRoster(
            team_key="470.l.1308208.t.1",
            players=(YahooRosterPlayer(
                "p1", "James Cook", "RB", ("RB",), "BN", None
            ),),
            retrieved_at=NOW, payload_sha256="b" * 64,
        )
        with self.assertRaisesRegex(ValueError, "another Yahoo league"):
            resolve_transaction_for_league(
                transaction("James Cook signed"),
                league_key=LEAGUE, rosters=(other,),
            )

    def test_short_names_are_not_used_for_ambiguous_matching(self):
        result = resolve_transaction_for_league(
            transaction("Bills signed Joe."),
            league_key=LEAGUE,
            rosters=(roster(1, [("p1", "Joe", "RB")]),),
        )
        self.assertEqual(result.status, "unmatched")


if __name__ == "__main__":
    unittest.main()
