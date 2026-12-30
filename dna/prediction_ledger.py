"""Append-only SQLite prediction ledger with explicit outcome corrections."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256
import math
import sqlite3


class LedgerConflictError(RuntimeError):
    """Raised when an immutable prediction/outcome would be overwritten."""


@dataclass(frozen=True)
class PredictionRecord:
    prediction_id: str
    league_key: str
    team_key: str
    opponent_team_key: str
    season: int
    week: int
    predicted_score: float
    predicted_win_probability: float
    model_version: str
    input_hash: str
    confidence: float
    created_at: datetime


@dataclass(frozen=True)
class OutcomeRecord:
    prediction_id: str
    revision: int
    actual_score: float
    actual_win: bool | None
    source: str
    recorded_at: datetime
    correction_note: str | None


@dataclass(frozen=True)
class CalibrationSummary:
    sample_size: int
    score_mae: float | None
    brier_score: float | None
    win_accuracy: float | None


def _utc(value: datetime, label: str) -> str:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{label} must be timezone-aware")
    return value.astimezone(timezone.utc).isoformat()


def _finite(value: float, label: str) -> float:
    result = float(value)
    if not math.isfinite(result):
        raise ValueError(f"{label} must be finite")
    return result


def prediction_identity(
    league_key: str, team_key: str, opponent_team_key: str,
    season: int, week: int, model_version: str, input_hash: str,
) -> str:
    raw = "\x1f".join((
        league_key, team_key, opponent_team_key, str(season), str(week),
        model_version, input_hash,
    )).encode("utf-8")
    return "dna-pred-" + sha256(raw).hexdigest()


class SQLitePredictionLedger:
    """Predictions are immutable; outcome corrections are append-only revisions."""

    def __init__(self, path: str = ":memory:") -> None:
        self.connection = sqlite3.connect(path)
        self.connection.execute("PRAGMA foreign_keys = ON")
        self.connection.executescript("""
            CREATE TABLE IF NOT EXISTS predictions (
                prediction_id TEXT PRIMARY KEY,
                league_key TEXT NOT NULL,
                team_key TEXT NOT NULL,
                opponent_team_key TEXT NOT NULL,
                season INTEGER NOT NULL,
                week INTEGER NOT NULL,
                predicted_score REAL NOT NULL,
                predicted_win_probability REAL NOT NULL,
                model_version TEXT NOT NULL,
                input_hash TEXT NOT NULL,
                confidence REAL NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS prediction_outcomes (
                prediction_id TEXT NOT NULL,
                revision INTEGER NOT NULL,
                actual_score REAL NOT NULL,
                actual_win INTEGER,
                source TEXT NOT NULL,
                recorded_at TEXT NOT NULL,
                correction_note TEXT,
                PRIMARY KEY (prediction_id, revision),
                FOREIGN KEY (prediction_id) REFERENCES predictions(prediction_id)
            );
            CREATE INDEX IF NOT EXISTS idx_predictions_league_week
                ON predictions(league_key, season, week);
        """)
        self.connection.commit()

    def record_prediction(
        self, *, league_key: str, team_key: str, opponent_team_key: str,
        season: int, week: int, predicted_score: float,
        predicted_win_probability: float, model_version: str,
        input_hash: str, confidence: float, created_at: datetime,
    ) -> PredictionRecord:
        if not league_key.strip() or not model_version.strip():
            raise ValueError("league_key and model_version are required")
        if not team_key.startswith(league_key + ".t.") or not opponent_team_key.startswith(league_key + ".t."):
            raise ValueError("prediction team keys must belong to the exact league")
        if team_key == opponent_team_key:
            raise ValueError("team and opponent must differ")
        if season < 1999 or not 1 <= week <= 30:
            raise ValueError("season or week is outside supported range")
        score = _finite(predicted_score, "predicted_score")
        probability = _finite(predicted_win_probability, "predicted_win_probability")
        certainty = _finite(confidence, "confidence")
        if not 0 <= probability <= 1 or not 0 <= certainty <= 1:
            raise ValueError("probability and confidence must be between zero and one")
        if len(input_hash) != 64 or any(ch not in "0123456789abcdef" for ch in input_hash.casefold()):
            raise ValueError("input_hash must be a SHA-256 hex digest")
        input_hash = input_hash.casefold()
        created = _utc(created_at, "created_at")
        prediction_id = prediction_identity(
            league_key, team_key, opponent_team_key, season, week,
            model_version, input_hash,
        )
        record = PredictionRecord(
            prediction_id, league_key, team_key, opponent_team_key, season, week,
            score, probability, model_version, input_hash, certainty, created_at.astimezone(timezone.utc),
        )
        values = (
            prediction_id, league_key, team_key, opponent_team_key, season, week,
            score, probability, model_version, input_hash, certainty, created,
        )
        with self.connection:
            self.connection.execute("""
                INSERT OR IGNORE INTO predictions VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, values)
            existing = self.connection.execute(
                "SELECT * FROM predictions WHERE prediction_id = ?", (prediction_id,)
            ).fetchone()
            if existing != values:
                raise LedgerConflictError("prediction identity already exists with different immutable content")
        return record

    def record_outcome(
        self, prediction_id: str, *, actual_score: float,
        actual_win: bool | None, source: str,
        recorded_at: datetime, correction_note: str | None = None,
    ) -> OutcomeRecord:
        score = _finite(actual_score, "actual_score")
        if not source.strip():
            raise ValueError("outcome source is required")
        recorded = _utc(recorded_at, "recorded_at")
        if actual_win is not None and not isinstance(actual_win, bool):
            raise ValueError("actual_win must be boolean or None")
        with self.connection:
            exists = self.connection.execute(
                "SELECT 1 FROM predictions WHERE prediction_id = ?", (prediction_id,)
            ).fetchone()
            if not exists:
                raise KeyError("prediction_id does not exist")
            latest = self.connection.execute("""
                SELECT revision, actual_score, actual_win, source, recorded_at, correction_note
                FROM prediction_outcomes WHERE prediction_id = ?
                ORDER BY revision DESC LIMIT 1
            """, (prediction_id,)).fetchone()
            actual_win_value = None if actual_win is None else int(actual_win)
            if latest is not None:
                same = (
                    float(latest[1]) == score
                    and latest[2] == actual_win_value
                    and latest[3] == source
                )
                if same:
                    return OutcomeRecord(
                        prediction_id, latest[0], score, actual_win,
                        source, datetime.fromisoformat(latest[4]), latest[5],
                    )
                if not correction_note or not correction_note.strip():
                    raise LedgerConflictError(
                        "outcome differs from latest revision; correction_note is required"
                    )
                revision = int(latest[0]) + 1
            else:
                if correction_note:
                    raise ValueError("correction_note is only valid for a correction")
                revision = 1
            self.connection.execute("""
                INSERT INTO prediction_outcomes VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (
                prediction_id, revision, score, actual_win_value, source,
                recorded, correction_note,
            ))
        return OutcomeRecord(
            prediction_id, revision, score, actual_win, source,
            recorded_at.astimezone(timezone.utc), correction_note,
        )

    def calibration_summary(self, *, league_key: str | None = None) -> CalibrationSummary:
        query = """
            SELECT p.predicted_score, p.predicted_win_probability,
                   o.actual_score, o.actual_win
            FROM predictions p
            JOIN prediction_outcomes o ON o.prediction_id = p.prediction_id
            WHERE o.revision = (
                SELECT MAX(o2.revision) FROM prediction_outcomes o2
                WHERE o2.prediction_id = p.prediction_id
            )
        """
        params: tuple = ()
        if league_key is not None:
            query += " AND p.league_key = ?"
            params = (league_key,)
        rows = self.connection.execute(query, params).fetchall()
        if not rows:
            return CalibrationSummary(0, None, None, None)
        errors = [abs(float(row[0]) - float(row[2])) for row in rows]
        brier_rows = [
            (float(row[1]) - float(row[3])) ** 2
            for row in rows if row[3] is not None
        ]
        accuracy_rows = [
            (float(row[1]) >= 0.5) == bool(row[3])
            for row in rows if row[3] is not None
        ]
        return CalibrationSummary(
            sample_size=len(rows),
            score_mae=sum(errors) / len(errors),
            brier_score=sum(brier_rows) / len(brier_rows) if brier_rows else None,
            win_accuracy=sum(accuracy_rows) / len(accuracy_rows) if accuracy_rows else None,
        )

    def close(self) -> None:
        self.connection.close()
