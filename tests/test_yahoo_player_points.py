import unittest
from datetime import datetime, timezone

from dna.yahoo_api import YahooApiError, YahooFantasyReadOnlyClient

NOW = datetime(2026, 12, 19, 12, tzinfo=timezone.utc)
LEAGUE = "470.l.131831"
P1 = "470.p.101"
P2 = "470.p.102"


def player_xml(player_key, points="12.5", stat_value="250"):
    point_block = (
        f"<player_points><total>{points}</total></player_points>"
        if points is not None else ""
    )
    return f"""<player><player_key>{player_key}</player_key>
    {point_block}
    <player_stats><stats><stat><stat_id>4</stat_id>
    <value>{stat_value}</value></stat></stats></player_stats></player>"""


def document(*players, league=LEAGUE):
    return (
        "<fantasy_content><league><league_key>" + league + "</league_key><players>"
        + "".join(players)
        + "</players></league></fantasy_content>"
    )


class YahooPlayerWeekPointsTests(unittest.TestCase):
    def client(self, responses):
        calls = []
        def transport(url, token, timeout):
            calls.append(url)
            return responses.pop(0)
        client = YahooFantasyReadOnlyClient(
            "runtime-token", transport=transport, clock=lambda: NOW
        )
        return client, calls

    def test_fetches_historical_player_points_in_league_scoring_context(self):
        client, calls = self.client([
            document(player_xml(P1), player_xml(P2, "0", "0"))
        ])
        result = client.fetch_weekly_player_points(LEAGUE, [P1, P2], 15)
        self.assertTrue(result.complete)
        self.assertEqual(result.players[0].points, 12.5)
        self.assertEqual(result.players[0].stats, (("4", "250"),))
        self.assertEqual(result.players[1].points, 0.0)
        self.assertIn(f"league/{LEAGUE}/players;player_keys={P1},{P2}/stats;type=week;week=15", calls[0])

    def test_missing_player_points_are_unknown_not_zero(self):
        client, _ = self.client([document(player_xml(P1, None))])
        result = client.fetch_weekly_player_points(LEAGUE, [P1], 15)
        self.assertFalse(result.complete)
        self.assertIsNone(result.players[0].points)

    def test_missing_player_response_is_reported(self):
        client, _ = self.client([document(player_xml(P1))])
        result = client.fetch_weekly_player_points(LEAGUE, [P1, P2], 15)
        self.assertFalse(result.complete)
        self.assertEqual(result.missing_player_keys, (P2,))

    def test_chunks_large_player_lists(self):
        client, calls = self.client([
            document(player_xml(P1)), document(player_xml(P2))
        ])
        result = client.fetch_weekly_player_points(
            LEAGUE, [P1, P2], 15, chunk_size=1
        )
        self.assertTrue(result.complete)
        self.assertEqual(len(calls), 2)

    def test_rejects_player_key_from_another_game(self):
        client, calls = self.client([])
        with self.assertRaisesRegex(ValueError, "requested Yahoo game"):
            client.fetch_weekly_player_points(LEAGUE, ["461.p.101"], 15)
        self.assertEqual(calls, [])

    def test_rejects_response_from_another_league(self):
        client, _ = self.client([document(player_xml(P1), league="470.l.999")])
        with self.assertRaisesRegex(YahooApiError, "another league"):
            client.fetch_weekly_player_points(LEAGUE, [P1], 15)

    def test_rejects_unrequested_player_key(self):
        client, _ = self.client([document(player_xml(P2))])
        with self.assertRaisesRegex(YahooApiError, "unrequested player"):
            client.fetch_weekly_player_points(LEAGUE, [P1], 15)

    def test_non_finite_or_placeholder_points_remain_unknown(self):
        client, _ = self.client([document(player_xml(P1, "nan"))])
        result = client.fetch_weekly_player_points(LEAGUE, [P1], 15)
        self.assertFalse(result.complete)
        self.assertIsNone(result.players[0].points)

        client, _ = self.client([document(player_xml(P1, "DNP"))])
        result = client.fetch_weekly_player_points(LEAGUE, [P1], 15)
        self.assertFalse(result.complete)
        self.assertIsNone(result.players[0].points)


if __name__ == "__main__":
    unittest.main()
