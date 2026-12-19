import unittest
from unittest.mock import Mock

from dna.yahoo_api import YahooApiError, YahooFantasyScheduleClient


def _xml(team_key, opponent):
    return f"""<fantasy_content><team><team_key>{team_key}</team_key><matchups>
    <matchup><week>16</week><matchup_id>801</matchup_id><teams>
    <team><team_key>{team_key}</team_key></team><team><team_key>{opponent}</team_key></team>
    </teams></matchup></matchups></team></fantasy_content>"""


class YahooApiTests(unittest.TestCase):
    def test_authenticated_client_fetches_each_team_and_combines_schedule(self):
        league = "470.l.131831"
        a, b = f"{league}.t.8", f"{league}.t.9"
        calls = []

        def transport(url, token, timeout):
            calls.append((url, token, timeout))
            return _xml(a, b) if f"/{a}/" in url else _xml(b, a)

        result = YahooFantasyScheduleClient("runtime-token", transport=transport).fetch_team_matchups(
            league, [a, b], [16]
        )
        self.assertTrue(result.complete)
        self.assertEqual(len(result.matchups), 1)
        self.assertEqual(len(calls), 2)
        self.assertTrue(all(call[1] == "runtime-token" for call in calls))
        self.assertTrue(all("matchups;weeks=16" in call[0] for call in calls))

    def test_client_rejects_team_key_from_another_league_before_network(self):
        transport = Mock()
        client = YahooFantasyScheduleClient("runtime-token", transport=transport)
        with self.assertRaisesRegex(ValueError, "belong"):
            client.fetch_team_matchups("470.l.131831", ["470.l.999.t.1"], [16])
        transport.assert_not_called()

    def test_client_fails_closed_when_provider_response_has_no_matchup(self):
        league = "470.l.131831"
        a, b = f"{league}.t.8", f"{league}.t.9"

        def transport(url, token, timeout):
            if f"/{a}/" in url:
                return _xml(a, b)
            return f"<fantasy_content><team><team_key>{b}</team_key><matchups /></team></fantasy_content>"

        with self.assertRaisesRegex(YahooApiError, "coverage incomplete"):
            YahooFantasyScheduleClient("runtime-token", transport=transport).fetch_team_matchups(
                league, [a, b], [16]
            )

    def test_client_rejects_missing_token(self):
        with self.assertRaisesRegex(ValueError, "access token"):
            YahooFantasyScheduleClient("")


if __name__ == "__main__":
    unittest.main()
