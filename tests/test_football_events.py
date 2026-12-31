import tempfile
import unittest
from pathlib import Path

from dna.football_events import FootballEvent, ingest_football_events
from dna.warehouse import HistoricalWarehouse

AS_OF = "2026-12-17T20:00:00Z"


def event(**overrides):
    values = dict(
        provider_id="league_wire", source_event_id="injury-001",
        source_url="https://provider.example/injury-001",
        event_type="injury_status", entity_type="player", entity_id="player1",
        entity_name="Player One", team_id="team1", team_name="Team One",
        status="questionable", event_at="2026-12-17T15:00:00Z",
        retrieved_at="2026-12-17T15:05:00Z", season=2026, week=16,
        details=(("body_area", "lower_body"), ("practice_note", "limited")),
    )
    values.update(overrides)
    return FootballEvent(**values)


class Adapter:
    provider_id = "league_wire"

    def __init__(self, rows):
        self.rows = rows

    def fetch_football_events(self, *, as_of):
        return self.rows


class FootballEventTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = HistoricalWarehouse(Path(self.temp.name) / "events.sqlite3")

    def test_migrates_existing_v1_database(self):
        import sqlite3
        path = Path(self.temp.name) / "legacy.sqlite3"
        with sqlite3.connect(path) as db:
            db.execute("CREATE TABLE warehouse_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
            db.execute("INSERT INTO warehouse_meta VALUES ('schema_version','1')")
        store = HistoricalWarehouse(path)
        self.assertEqual(store.integrity_check(), "ok")
        with sqlite3.connect(path) as db:
            version = db.execute("SELECT value FROM warehouse_meta WHERE key='schema_version'").fetchone()[0]
        self.assertEqual(version, "3")

    def test_migrates_v2_facts_with_missing_observed_at_column(self):
        import sqlite3
        path = Path(self.temp.name) / "legacy-v2.sqlite3"
        with sqlite3.connect(path) as db:
            db.execute("CREATE TABLE warehouse_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
            db.execute("INSERT INTO warehouse_meta VALUES ('schema_version','2')")
            db.execute("""CREATE TABLE source_snapshots (
                snapshot_id TEXT PRIMARY KEY, provider_id TEXT NOT NULL,
                source_event_id TEXT NOT NULL, retrieved_at TEXT NOT NULL,
                payload_json TEXT NOT NULL, payload_sha256 TEXT NOT NULL,
                UNIQUE(provider_id, source_event_id))""")
            db.execute("""CREATE TABLE historical_facts (
                fact_id TEXT PRIMARY KEY,
                snapshot_id TEXT NOT NULL REFERENCES source_snapshots(snapshot_id),
                entity_type TEXT NOT NULL, entity_id TEXT NOT NULL,
                entity_name TEXT NOT NULL, metric TEXT NOT NULL,
                value REAL NOT NULL, unit TEXT NOT NULL, event_at TEXT NOT NULL,
                retrieved_at TEXT NOT NULL, season INTEGER, week INTEGER,
                league_id TEXT, scoring_config_id TEXT,
                UNIQUE(snapshot_id, entity_type, entity_id, metric, event_at, league_id))""")
        store = HistoricalWarehouse(path)
        self.assertEqual(store.integrity_check(), "ok")
        with sqlite3.connect(path) as db:
            columns = {row[1] for row in db.execute("PRAGMA table_info(historical_facts)")}
            version = db.execute("SELECT value FROM warehouse_meta WHERE key='schema_version'").fetchone()[0]
        self.assertIn("observed_at", columns)
        self.assertEqual(version, "3")

    def test_ingests_injury_and_depth_chart_events(self):
        rows = [event(), event(source_event_id="depth-1", event_type="depth_chart_change",
                               status="promoted", details=(("position", "RB"),))]
        result = ingest_football_events(Adapter(rows), self.store, as_of=AS_OF)
        self.assertEqual(result["records_accepted"], 2)
        self.assertEqual(len(self.store.list_events(entity_id="player1")), 2)

    def test_filters_events_as_of_retrieval_time(self):
        ingest_football_events(Adapter([event()]), self.store, as_of=AS_OF)
        self.assertEqual(len(self.store.list_events(as_of="2026-12-17T15:04:00Z")), 0)
        self.assertEqual(len(self.store.list_events(as_of="2026-12-17T15:05:00Z")), 1)

    def test_provider_identity_and_status_validation(self):
        rows = [event(provider_id="other"), event(source_event_id="bad", status="maybe")]
        result = ingest_football_events(Adapter(rows), self.store, as_of=AS_OF)
        self.assertEqual(result["records_rejected"], 2)

    def test_rejects_future_retrieval_and_naive_timestamp(self):
        rows = [event(retrieved_at="2026-12-17T21:00:00Z"),
                event(source_event_id="naive", event_at="2026-12-17T15:00:00")]
        result = ingest_football_events(Adapter(rows), self.store, as_of=AS_OF)
        self.assertEqual(result["records_rejected"], 2)

    def test_duplicate_retry_is_idempotent(self):
        first = ingest_football_events(Adapter([event()]), self.store, as_of=AS_OF)
        second = ingest_football_events(Adapter([event()]), self.store, as_of=AS_OF)
        self.assertEqual(first["records_accepted"], 1)
        self.assertEqual(second["records_accepted"], 1)
        self.assertEqual(len(self.store.list_events()), 1)

    def test_changed_event_same_source_id_is_rejected(self):
        ingest_football_events(Adapter([event()]), self.store, as_of=AS_OF)
        changed = event(status="out")
        result = ingest_football_events(Adapter([changed]), self.store, as_of=AS_OF)
        self.assertEqual(result["records_rejected"], 1)
        self.assertIn("conflicting", result["errors"][0]["reason"].lower())

    def test_correction_requires_existing_event_and_preserves_link(self):
        ingest_football_events(Adapter([event()]), self.store, as_of=AS_OF)
        correction = event(source_event_id="injury-002", status="out",
                           correction_of="e4e9e4c2-not-real")
        rejected = ingest_football_events(Adapter([correction]), self.store, as_of=AS_OF)
        self.assertEqual(rejected["records_rejected"], 1)

    def test_team_and_player_events_can_be_searched_separately(self):
        rows = [event(), event(source_event_id="team-coach", entity_type="team",
                               entity_id="team1", entity_name="Team One",
                               event_type="coaching_change", status="interim_head_coach")]
        ingest_football_events(Adapter(rows), self.store, as_of=AS_OF)
        self.assertEqual(len(self.store.list_events(entity_id="player1")), 1)
        self.assertEqual(len(self.store.list_events(event_type="coaching_change")), 1)

    def test_event_rows_are_append_only(self):
        import sqlite3
        ingest_football_events(Adapter([event()]), self.store, as_of=AS_OF)
        with sqlite3.connect(self.store.database) as db:
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute("UPDATE football_events SET status='out'")
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute("DELETE FROM football_events")

    def test_correction_can_reference_existing_event(self):
        original = event()
        ingest_football_events(Adapter([original]), self.store, as_of=AS_OF)
        original_id = __import__("hashlib").sha256(
            b"league_wire|injury-001|event").hexdigest()
        correction = event(source_event_id="injury-002", status="out",
                           correction_of=original_id,
                           event_at="2026-12-17T16:00:00Z",
                           retrieved_at="2026-12-17T16:05:00Z")
        result = ingest_football_events(Adapter([correction]), self.store, as_of=AS_OF)
        self.assertEqual(result["records_accepted"], 1)
        records = self.store.list_events(entity_id="player1")
        self.assertEqual(records[-1]["correction_of"], original_id)


if __name__ == "__main__":
    unittest.main()
