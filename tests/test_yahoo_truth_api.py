import unittest
from datetime import datetime, timezone
from unittest.mock import Mock

from dna.yahoo_api import YahooApiError, YahooFantasyReadOnlyClient

NOW = datetime(2026, 12, 19, 12, tzinfo=timezone.utc)
LEAGUE = "470.l.131831"
TEAMS = (f"{LEAGUE}.t.1", f"{LEAGUE}.t.2")


def xml(team_key=None, league_key=LEAGUE):
    team = f"<team><team_key>{team_key}</team_key></team>" if team_key else ""
    return (
        "<fantasy_content><league><league_key>"
        f"{league_key}</league_key>{team}</league></fantasy_content>"
    )


class YahooTruthApiTests(unittest.TestCase):
    def test_fetches_settings_teams_standings_and_every_roster(self):
        calls = []

        def transport(url, token, timeout):
            calls.append((url, token, timeout))
            team = next((key for key in TEAMS if f"/{key}/" in url), None)
            if "/game/" in url:
                return "<fantasy_content><game><game_key>470</game_key></game></fantasy_content>"
            return xml(team)

        client = YahooFantasyReadOnlyClient(
            "runtime-token", transport=transport, clock=lambda: NOW
        )
        snapshots = client.fetch_league_truth_resources(LEAGUE, TEAMS, 16)
        self.assertEqual(len(snapshots), 6)
        self.assertEqual(len(calls), 6)
        self.assertTrue(all(call[1] == "runtime-token" for call in calls))
        self.assertTrue(all(len(item.payload_sha256) == 64 for item in snapshots))
        self.assertEqual(
            [item.resource_name for item in snapshots[:3]],
            [f"league/{LEAGUE}/settings", f"league/{LEAGUE}/teams",
             f"league/{LEAGUE}/standings"],
        )
        self.assertEqual(snapshots[3].resource_name, "game/470/stat_categories")
        self.assertEqual({item.team_key for item in snapshots[4:]}, set(TEAMS))
        self.assertTrue(all(item.retrieved_at == NOW for item in snapshots))

    def test_rejects_cross_league_team_before_network(self):
        transport = Mock()
        client = YahooFantasyReadOnlyClient("runtime-token", transport=transport)
        with self.assertRaisesRegex(ValueError, "belong"):
            client.fetch_league_truth_resources(
                LEAGUE, ("470.l.1308208.t.1",), 16
            )
        transport.assert_not_called()

    def test_rejects_cross_league_response(self):
        client = YahooFantasyReadOnlyClient(
            "runtime-token",
            transport=lambda url, token, timeout: xml(league_key="470.l.1308208"),
        )
        with self.assertRaisesRegex(YahooApiError, "different league"):
            client.fetch_league_truth_resources(LEAGUE, TEAMS, 16)

    def test_rejects_malformed_xml(self):
        client = YahooFantasyReadOnlyClient(
            "runtime-token", transport=lambda url, token, timeout: "<not-closed>"
        )
        with self.assertRaisesRegex(YahooApiError, "malformed XML"):
            client.fetch_league_truth_resources(LEAGUE, TEAMS, 16)

    def test_naive_clock_rejected(self):
        client = YahooFantasyReadOnlyClient(
            "runtime-token",
            transport=lambda url, token, timeout: xml(),
            clock=lambda: datetime(2026, 12, 19),
        )
        with self.assertRaisesRegex(ValueError, "timezone-aware"):
            client.fetch_league_truth_resources(LEAGUE, TEAMS, 16)


if __name__ == "__main__":
    unittest.main()
