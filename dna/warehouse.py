"""Append-only SQLite warehouse for sourced historical football observations.

This is a local persistence adapter, not a live feed connector. Feed adapters
must authenticate externally and pass validated, timestamped source payloads.
"""
from __future__ import annotations

import hashlib
import json
import math
import sqlite3
from dataclasses import asdict
from pathlib import Path
from typing import Any

from .calibration import ForecastRecord, OutcomeObservation


SCHEMA_VERSION = 3


def _aware(value: str, field: str) -> str:
    from datetime import datetime
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError(f"{field} must include a timezone.")
    return value


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


class HistoricalWarehouse:
    """Append-only persistence for forecasts, outcomes, source snapshots and facts."""

    def __init__(self, database: str | Path):
        self.database = str(database)
        self._initialize()

    def _connect(self):
        connection = sqlite3.connect(self.database)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    def _initialize(self) -> None:
        with self._connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS warehouse_meta (
                    key TEXT PRIMARY KEY, value TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS source_snapshots (
                    snapshot_id TEXT PRIMARY KEY,
                    provider_id TEXT NOT NULL,
                    source_event_id TEXT NOT NULL,
                    retrieved_at TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    payload_sha256 TEXT NOT NULL,
                    UNIQUE(provider_id, source_event_id)
                );
                CREATE TABLE IF NOT EXISTS historical_facts (
                    fact_id TEXT PRIMARY KEY,
                    snapshot_id TEXT NOT NULL REFERENCES source_snapshots(snapshot_id),
                    entity_type TEXT NOT NULL,
                    entity_id TEXT NOT NULL,
                    entity_name TEXT NOT NULL,
                    metric TEXT NOT NULL,
                    value REAL NOT NULL,
                    unit TEXT NOT NULL,
                    event_at TEXT NOT NULL,
                    observed_at TEXT,
                    retrieved_at TEXT NOT NULL,
                    season INTEGER,
                    week INTEGER,
                    league_id TEXT,
                    scoring_config_id TEXT,
                    UNIQUE(snapshot_id, entity_type, entity_id, metric, event_at, league_id)
                );
                CREATE TABLE IF NOT EXISTS prediction_forecasts (
                    forecast_id TEXT PRIMARY KEY,
                    issued_at TEXT NOT NULL,
                    record_json TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS prediction_outcomes (
                    outcome_id TEXT PRIMARY KEY,
                    forecast_id TEXT NOT NULL REFERENCES prediction_forecasts(forecast_id),
                    observed_at TEXT NOT NULL,
                    record_json TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS football_events (
                    event_id TEXT PRIMARY KEY,
                    snapshot_id TEXT NOT NULL REFERENCES source_snapshots(snapshot_id),
                    event_type TEXT NOT NULL,
                    entity_type TEXT NOT NULL,
                    entity_id TEXT NOT NULL,
                    entity_name TEXT NOT NULL,
                    team_id TEXT NOT NULL,
                    team_name TEXT NOT NULL,
                    related_entity_id TEXT,
                    related_entity_name TEXT,
                    status TEXT NOT NULL,
                    event_at TEXT NOT NULL,
                    retrieved_at TEXT NOT NULL,
                    season INTEGER,
                    week INTEGER,
                    correction_of TEXT,
                    details_json TEXT NOT NULL,
                    UNIQUE(snapshot_id, event_type, entity_id, event_at)
                );
                CREATE TRIGGER IF NOT EXISTS immutable_events_update
                    BEFORE UPDATE ON football_events BEGIN SELECT RAISE(ABORT, 'append-only table'); END;
                CREATE TRIGGER IF NOT EXISTS immutable_events_delete
                    BEFORE DELETE ON football_events BEGIN SELECT RAISE(ABORT, 'append-only table'); END;
                CREATE TRIGGER IF NOT EXISTS immutable_snapshots_update
                    BEFORE UPDATE ON source_snapshots BEGIN SELECT RAISE(ABORT, 'append-only table'); END;
                CREATE TRIGGER IF NOT EXISTS immutable_snapshots_delete
                    BEFORE DELETE ON source_snapshots BEGIN SELECT RAISE(ABORT, 'append-only table'); END;
                CREATE TRIGGER IF NOT EXISTS immutable_facts_update
                    BEFORE UPDATE ON historical_facts BEGIN SELECT RAISE(ABORT, 'append-only table'); END;
                CREATE TRIGGER IF NOT EXISTS immutable_facts_delete
                    BEFORE DELETE ON historical_facts BEGIN SELECT RAISE(ABORT, 'append-only table'); END;
                CREATE TRIGGER IF NOT EXISTS immutable_forecasts_update
                    BEFORE UPDATE ON prediction_forecasts BEGIN SELECT RAISE(ABORT, 'append-only table'); END;
                CREATE TRIGGER IF NOT EXISTS immutable_forecasts_delete
                    BEFORE DELETE ON prediction_forecasts BEGIN SELECT RAISE(ABORT, 'append-only table'); END;
                CREATE TRIGGER IF NOT EXISTS immutable_outcomes_update
                    BEFORE UPDATE ON prediction_outcomes BEGIN SELECT RAISE(ABORT, 'append-only table'); END;
                CREATE TRIGGER IF NOT EXISTS immutable_outcomes_delete
                    BEFORE DELETE ON prediction_outcomes BEGIN SELECT RAISE(ABORT, 'append-only table'); END;
            """)
            current = db.execute("SELECT value FROM warehouse_meta WHERE key='schema_version'").fetchone()
            if current and int(current["value"]) not in (1, 2, SCHEMA_VERSION):
                raise RuntimeError("Unsupported warehouse schema version; migration required.")
            fact_columns = {row["name"] for row in db.execute("PRAGMA table_info(historical_facts)")}
            if "observed_at" not in fact_columns:
                db.execute("ALTER TABLE historical_facts ADD COLUMN observed_at TEXT")
            db.execute("INSERT INTO warehouse_meta(key,value) VALUES('schema_version',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                       (str(SCHEMA_VERSION),))

    def append_snapshot(self, *, snapshot_id: str, provider_id: str,
                        source_event_id: str, retrieved_at: str,
                        payload: dict[str, Any]) -> str:
        for value, label in ((snapshot_id, "snapshot_id"), (provider_id, "provider_id"),
                             (source_event_id, "source_event_id")):
            if not value.strip():
                raise ValueError(f"{label} is required.")
        _aware(retrieved_at, "retrieved_at")
        payload_json = _canonical(payload)
        digest = hashlib.sha256(payload_json.encode("utf-8")).hexdigest()
        with self._connect() as db:
            existing = db.execute(
                "SELECT snapshot_id,payload_sha256 FROM source_snapshots WHERE provider_id=? AND source_event_id=?",
                (provider_id, source_event_id)).fetchone()
            if existing:
                if existing["payload_sha256"] == digest and existing["snapshot_id"] == snapshot_id:
                    return digest
                raise ValueError("Conflicting payload for existing provider/source event; correction requires a new source event ID.")
            db.execute("""INSERT INTO source_snapshots
                (snapshot_id,provider_id,source_event_id,retrieved_at,payload_json,payload_sha256)
                VALUES(?,?,?,?,?,?)""",
                (snapshot_id, provider_id, source_event_id, retrieved_at, payload_json, digest))
        return digest

    def append_fact(self, *, fact_id: str, snapshot_id: str, entity_type: str,
                    entity_id: str, entity_name: str, metric: str, value: float,
                    unit: str, event_at: str, retrieved_at: str,
                    observed_at: str | None = None,
                    season: int | None = None, week: int | None = None,
                    league_id: str | None = None,
                    scoring_config_id: str | None = None) -> None:
        required = (fact_id, snapshot_id, entity_type, entity_id, entity_name, metric, unit)
        if any(not x.strip() for x in required):
            raise ValueError("Fact identity, entity, metric and unit are required.")
        _aware(event_at, "event_at")
        _aware(retrieved_at, "retrieved_at")
        if observed_at is not None:
            _aware(observed_at, "observed_at")
            from datetime import datetime
            if datetime.fromisoformat(observed_at.replace("Z", "+00:00")) > datetime.fromisoformat(retrieved_at.replace("Z", "+00:00")):
                raise ValueError("observed_at cannot be later than retrieved_at.")
        if metric == "fantasy_points" and (not league_id or not scoring_config_id):
            raise ValueError("Fantasy-point facts require league_id and scoring_config_id.")
        if week is not None and not 1 <= week <= 18:
            raise ValueError("NFL week must be between 1 and 18.")
        if isinstance(value, bool):
            raise ValueError("Fact value must be a finite number.")
        numeric_value = float(value)
        if not math.isfinite(numeric_value):
            raise ValueError("Fact value must be a finite number.")
        values = (fact_id,snapshot_id,entity_type,entity_id,entity_name,metric,numeric_value,
                  unit,event_at,observed_at,retrieved_at,season,week,league_id,scoring_config_id)
        with self._connect() as db:
            existing = db.execute("SELECT * FROM historical_facts WHERE fact_id=?", (fact_id,)).fetchone()
            if existing:
                columns = ("fact_id","snapshot_id","entity_type","entity_id","entity_name","metric",
                           "value","unit","event_at","observed_at","retrieved_at","season","week","league_id",
                           "scoring_config_id")
                if tuple(existing[column] for column in columns) == values:
                    return
                raise ValueError("Conflicting content for existing historical fact ID.")
            db.execute("""INSERT INTO historical_facts
                (fact_id,snapshot_id,entity_type,entity_id,entity_name,metric,value,unit,
                 event_at,observed_at,retrieved_at,season,week,league_id,scoring_config_id)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", values)


    def append_event(self, *, event_id: str, snapshot_id: str, event_type: str,
                     entity_type: str, entity_id: str, entity_name: str,
                     team_id: str, team_name: str, status: str, event_at: str,
                     retrieved_at: str, details: dict[str, Any],
                     related_entity_id: str | None = None,
                     related_entity_name: str | None = None,
                     season: int | None = None, week: int | None = None,
                     correction_of: str | None = None) -> None:
        required = (event_id, snapshot_id, event_type, entity_type, entity_id,
                    entity_name, team_id, team_name, status)
        if any(not value.strip() for value in required):
            raise ValueError("Event identity, entity, team, type and status are required.")
        _aware(event_at, "event_at")
        _aware(retrieved_at, "retrieved_at")
        if week is not None and not 1 <= week <= 18:
            raise ValueError("NFL week must be between 1 and 18.")
        details_json = _canonical(details)
        values = (event_id, snapshot_id, event_type, entity_type, entity_id,
                  entity_name, team_id, team_name, related_entity_id,
                  related_entity_name, status, event_at, retrieved_at, season,
                  week, correction_of, details_json)
        with self._connect() as db:
            existing = db.execute("SELECT * FROM football_events WHERE event_id=?", (event_id,)).fetchone()
            if existing:
                columns = ("event_id","snapshot_id","event_type","entity_type","entity_id",
                           "entity_name","team_id","team_name","related_entity_id",
                           "related_entity_name","status","event_at","retrieved_at",
                           "season","week","correction_of","details_json")
                if tuple(existing[column] for column in columns) == values:
                    return
                raise ValueError("Conflicting content for existing football event ID.")
            if correction_of and db.execute(
                "SELECT 1 FROM football_events WHERE event_id=?", (correction_of,)).fetchone() is None:
                raise ValueError("Correction must reference an existing event.")
            db.execute("""INSERT INTO football_events
                (event_id,snapshot_id,event_type,entity_type,entity_id,entity_name,
                 team_id,team_name,related_entity_id,related_entity_name,status,event_at,
                 retrieved_at,season,week,correction_of,details_json)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", values)

    def list_events(self, *, entity_id: str | None = None,
                    event_type: str | None = None, team_id: str | None = None,
                    as_of: str | None = None) -> list[dict]:
        query = "SELECT * FROM football_events WHERE 1=1"
        args: list[Any] = []
        for column, value in (("entity_id", entity_id), ("event_type", event_type),
                              ("team_id", team_id)):
            if value is not None:
                query += f" AND {column}=?"
                args.append(value)
        if as_of is not None:
            _aware(as_of, "as_of")
            query += " AND retrieved_at<=?"
            args.append(as_of)
        query += " ORDER BY event_at,event_id"
        with self._connect() as db:
            rows = [dict(row) for row in db.execute(query, args)]
        for row in rows:
            row["details"] = json.loads(row.pop("details_json"))
        return rows

    def append_forecast(self, forecast: ForecastRecord) -> None:
        forecast.validate()
        with self._connect() as db:
            db.execute("INSERT INTO prediction_forecasts VALUES(?,?,?)",
                       (forecast.forecast_id, forecast.issued_at, _canonical(asdict(forecast))))

    def append_outcome(self, outcome: OutcomeObservation) -> None:
        with self._connect() as db:
            row = db.execute("SELECT record_json FROM prediction_forecasts WHERE forecast_id=?",
                             (outcome.forecast_id,)).fetchone()
            if row is None:
                raise ValueError("Outcome references a forecast not in this warehouse.")
            data = json.loads(row["record_json"])
            forecast = ForecastRecord(**data)
            outcome.validate(forecast)
            if _aware(outcome.observed_at, "observed_at") < _aware(forecast.issued_at, "issued_at"):
                raise ValueError("Outcome observation cannot precede forecast issuance.")
            db.execute("INSERT INTO prediction_outcomes VALUES(?,?,?,?)",
                       (outcome.outcome_id, outcome.forecast_id, outcome.observed_at,
                        _canonical(asdict(outcome))))

    def load_calibration_records(self) -> tuple[tuple[ForecastRecord, ...],
                                                tuple[OutcomeObservation, ...]]:
        with self._connect() as db:
            forecasts = tuple(ForecastRecord(**json.loads(r["record_json"]))
                              for r in db.execute("SELECT record_json FROM prediction_forecasts ORDER BY issued_at"))
            outcomes = tuple(OutcomeObservation(**json.loads(r["record_json"]))
                             for r in db.execute("SELECT record_json FROM prediction_outcomes ORDER BY observed_at"))
        return forecasts, outcomes

    def list_facts(self, *, entity_id: str | None = None,
                   metric: str | None = None, league_id: str | None = None) -> list[dict]:
        query = "SELECT * FROM historical_facts WHERE 1=1"
        args: list[Any] = []
        for column, value in (("entity_id", entity_id), ("metric", metric), ("league_id", league_id)):
            if value is not None:
                query += f" AND {column}=?"
                args.append(value)
        query += " ORDER BY event_at, fact_id"
        with self._connect() as db:
            return [dict(row) for row in db.execute(query, args)]

    def integrity_check(self) -> str:
        with self._connect() as db:
            return str(db.execute("PRAGMA integrity_check").fetchone()[0])
