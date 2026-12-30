"""Historical NFL contract backfill adapter for nflverse's OverTheCap dataset.

The feed is historical and year-granular. It is intentionally kept separate
from timestamped live contract events: a year_signed field is not an exact
signing date and must never be converted into one.
"""
from __future__ import annotations

import csv
import io
import json
import math
import hashlib
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime, timezone

from .http_adapter import Transport, _https_get
from .models import EvidenceRecord, EvidenceStatus

NFLVERSE_CONTRACTS_URL = (
    "https://github.com/nflverse/nflverse-data/releases/download/"
    "contracts/historical_contracts.parquet"
)
SOURCE_NAME = "nflverse_over_the_cap_contracts"
REQUIRED_COLUMNS = {
    "player", "position", "team", "is_active", "year_signed",
    "years", "value", "apy", "guaranteed", "gsis_id", "otc_id",
}


@dataclass(frozen=True)
class HistoricalContractRecord:
    record_id: str
    player_id: str
    player_name: str
    position: str
    team: str
    is_active: bool
    year_signed: int
    years: int | None
    total_value_usd: int | None
    apy_usd: int | None
    guaranteed_usd: int | None
    evidence: EvidenceRecord
    data_quality_flags: tuple[str, ...] = ()
    contract_history: tuple[dict[str, object], ...] = ()


def _optional_number(value: str, field: str) -> float | None:
    if value.strip() == "":
        return None
    try:
        number = float(value)
    except ValueError as exc:
        raise ValueError(f"{field} must be numeric") from exc
    if not math.isfinite(number) or number < 0:
        raise ValueError(f"{field} must be a finite non-negative number")
    return number


def _millions_to_usd(value: str, field: str) -> int | None:
    number = _optional_number(value, field)
    return None if number is None else round(number * 1_000_000)


def _optional_int(value: str, field: str) -> int | None:
    number = _optional_number(value, field)
    if number is None:
        return None
    if not number.is_integer():
        raise ValueError(f"{field} must be a whole number")
    return int(number)


def _parse_bool(value: object) -> bool:
    if isinstance(value, bool):
        return value
    normalized = str(value).strip().casefold()
    if normalized in {"true", "1", "t", "yes"}:
        return True
    if normalized in {"false", "0", "f", "no"}:
        return False
    raise ValueError("is_active must be an explicit boolean")


@dataclass
class NflverseContractsAdapter:
    """Fetch and normalize historical contract rows; no credentials required."""

    transport: Transport = _https_get
    clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc)
    timeout_seconds: float = 20.0

    @property
    def source_name(self) -> str:
        return SOURCE_NAME

    def fetch_records(self) -> tuple[HistoricalContractRecord, ...]:
        if self.timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        retrieved_at = self.clock()
        if retrieved_at.tzinfo is None or retrieved_at.utcoffset() is None:
            raise ValueError("adapter clock must return a timezone-aware datetime")

        payload = self.transport(
            NFLVERSE_CONTRACTS_URL,
            {"Accept": "application/vnd.apache.parquet, application/octet-stream"},
            self.timeout_seconds,
        )
        if payload[:4] == b"PAR1":
            try:
                import pyarrow.parquet as parquet
                parquet_buffer = io.BytesIO(payload)
                schema_columns = set(parquet.read_schema(parquet_buffer).names)
                selected_columns = REQUIRED_COLUMNS | ({"contract_history"} & schema_columns)
                parquet_buffer.seek(0)
                table = parquet.read_table(parquet_buffer, columns=sorted(selected_columns))
                parquet_rows = table.to_pylist()
            except ImportError as exc:
                raise RuntimeError(
                    "pyarrow is required to parse the live nflverse Parquet contract feed"
                ) from exc
            except Exception as exc:
                raise ValueError("nflverse contracts response is not valid Parquet") from exc
            columns = set(table.column_names)
            reader_rows = [
                {
                    key: (
                        "" if value is None
                        else value if isinstance(value, (list, dict))
                        else str(value).lower() if isinstance(value, bool)
                        else str(value)
                    )
                    for key, value in row.items()
                }
                for row in parquet_rows
            ]
        else:
            try:
                text = payload.decode("utf-8-sig")
                reader = csv.DictReader(io.StringIO(text))
            except (UnicodeDecodeError, csv.Error) as exc:
                raise ValueError("nflverse contracts response is neither valid Parquet nor UTF-8 CSV") from exc
            columns = set(reader.fieldnames or ())
            reader_rows = list(reader)

        missing = REQUIRED_COLUMNS - columns
        if missing:
            raise ValueError(
                "nflverse contracts CSV is missing required columns: "
                + ", ".join(sorted(missing))
            )

        rows: list[HistoricalContractRecord] = []
        seen: set[str] = set()
        for index, row in enumerate(reader_rows):
            try:
                name = row["player"].strip()
                position = row["position"].strip()
                team = row["team"].strip()
                gsis_id = row["gsis_id"].strip()
                otc_id = row["otc_id"].strip()
                player_id = gsis_id or (f"otc:{otc_id}" if otc_id else "")
                record_id = f"{player_id}:{row['year_signed'].strip()}:{otc_id or 'no-otc-id'}"
                if not all((name, position, team, player_id)):
                    raise ValueError("player, position, team, and GSIS or OTC identity are required")
                if record_id in seen:
                    continue
                year_signed = _optional_int(row["year_signed"], "year_signed")
                if year_signed is None or year_signed > 2100:
                    raise ValueError(f"year_signed is missing or outside the supported range: {row['year_signed']!r}")
                years = _optional_int(row["years"], "years")
                if years is not None and years == 0:
                    raise ValueError("years must be positive when supplied")
                value = _millions_to_usd(row["value"], "value")
                apy = _millions_to_usd(row["apy"], "apy")
                guaranteed = _millions_to_usd(row["guaranteed"], "guaranteed")
                quality_flags = []
                if year_signed < 1900:
                    quality_flags.append("reported_signing_year_is_invalid_or_unknown")
                if year_signed > retrieved_at.year + 1:
                    quality_flags.append("reported_signing_year_is_in_future")
                if value is not None and guaranteed is not None and guaranteed > value:
                    quality_flags.append("reported_guarantees_exceed_total_value")
                raw_history = row.get("contract_history", [])
                if raw_history in ("", None):
                    raw_history = []
                if not isinstance(raw_history, list) or any(
                    not isinstance(entry, dict) for entry in raw_history
                ):
                    quality_flags.append("contract_history_payload_unusable")
                    raw_history = []
                evidence = EvidenceRecord(
                    evidence_id=f"nflverse-contract-{record_id}",
                    status=EvidenceStatus.INFERRED,
                    source=SOURCE_NAME,
                    retrieved_at=retrieved_at,
                    statement=(
                        f"Historical contract dataset record for {name} ({team}), "
                        f"signed year {year_signed}; values are dataset-reported."
                        + (f" Data-quality warnings: {', '.join(quality_flags)}."
                           if quality_flags else "")
                    ),
                    source_url=NFLVERSE_CONTRACTS_URL,
                )
                rows.append(HistoricalContractRecord(
                    record_id=record_id,
                    player_id=player_id,
                    player_name=name,
                    position=position,
                    team=team,
                    is_active=_parse_bool(row["is_active"]),
                    year_signed=year_signed,
                    years=years,
                    total_value_usd=value,
                    apy_usd=apy,
                    guaranteed_usd=guaranteed,
                    evidence=evidence,
                    data_quality_flags=tuple(quality_flags),
                    contract_history=tuple(raw_history),
                ))
                seen.add(record_id)
            except (KeyError, TypeError, ValueError) as exc:
                raise ValueError(f"invalid nflverse contract row {index}: {exc}") from exc
        return tuple(rows)


@dataclass(frozen=True)
class HistoricalContractEvent:
    """One year-granular contract-history entry; never fabricates a signing date."""

    event_id: str
    player_id: str
    player_name: str
    team: str
    position: str
    year_signed: int | None
    contract_type: str | None
    status: str | None
    years: int | None
    total_value_usd: int | None
    apy_usd: int | None
    guaranteed_usd: int | None
    amount_earned_usd: int | None
    effective_apy_usd: int | None
    percent_earned: float | None
    is_active: bool | None
    evidence: EvidenceRecord
    data_quality_flags: tuple[str, ...] = ()


def normalize_contract_history(
    records: Iterable[HistoricalContractRecord],
) -> tuple[HistoricalContractEvent, ...]:
    """Flatten preserved nested OverTheCap history into typed contract events."""
    output: list[HistoricalContractEvent] = []
    seen: set[str] = set()
    for parent in records:
        entries: list[dict[str, object] | None] = (
            list(parent.contract_history) if parent.contract_history else [None]
        )
        for entry in entries:
            entry = entry or {}
            flags = list(parent.data_quality_flags)

            def text_value(key: str, fallback: str = "") -> str:
                value = entry.get(key)
                return fallback if value is None or str(value).strip() == "" else str(value).strip()

            raw_year = entry.get("year_signed")
            if raw_year is None or str(raw_year).strip() == "":
                year = parent.year_signed if entry == {} else None
            else:
                try:
                    year = _optional_int(str(raw_year), "contract_history.year_signed")
                except ValueError:
                    year = None
                    flags.append("nested_signing_year_unusable")
            if year is not None and (year < 1900 or year > 2100):
                year = None
                flags.append("nested_signing_year_outside_supported_range")

            team = text_value("team", parent.team)
            contract_type = text_value("contract_type") or None
            status = text_value("status") or None

            def money(key: str, fallback: int | None = None) -> int | None:
                value = entry.get(key)
                if value is None or str(value).strip() == "":
                    return fallback if entry == {} else None
                try:
                    return _millions_to_usd(str(value), f"contract_history.{key}")
                except ValueError:
                    flags.append(f"nested_{key}_unusable")
                    return None

            def integer(key: str, fallback: int | None = None) -> int | None:
                value = entry.get(key)
                if value is None or str(value).strip() == "":
                    return fallback if entry == {} else None
                try:
                    return _optional_int(str(value), f"contract_history.{key}")
                except ValueError:
                    flags.append(f"nested_{key}_unusable")
                    return None

            percent_raw = entry.get("percent_earned")
            percent = None
            if percent_raw is not None and str(percent_raw).strip() != "":
                try:
                    percent = _optional_number(str(percent_raw), "contract_history.percent_earned")
                    if percent is not None and percent > 1:
                        flags.append("nested_percent_earned_outside_zero_to_one")
                except ValueError:
                    flags.append("nested_percent_earned_unusable")

            total = money("total", parent.total_value_usd)
            apy = money("apy", parent.apy_usd)
            guaranteed = money("guarantees", parent.guaranteed_usd)
            if total is not None and guaranteed is not None and guaranteed > total:
                flags.append("reported_guarantees_exceed_total_value")

            active = (
                True if status and status.casefold() == "active"
                else False if status
                else parent.is_active if entry == {}
                else None
            )
            years = integer("yrs", parent.years)
            amount_earned = money("amount_earned")
            effective_apy = money("effective_apy")

            identity_parts = (
                parent.player_id, team, str(year), contract_type or "",
                status or "", str(total), str(apy), str(guaranteed),
            )
            event_id = "contract-event-" + hashlib.sha256(
                "\x1f".join(identity_parts).encode("utf-8")
            ).hexdigest()[:24]
            if event_id in seen:
                continue
            seen.add(event_id)
            evidence = EvidenceRecord(
                evidence_id=f"{parent.evidence.evidence_id}-{event_id}",
                status=parent.evidence.status,
                source=parent.evidence.source,
                retrieved_at=parent.evidence.retrieved_at,
                statement=(
                    f"Historical contract entry for {parent.player_name} ({team}); "
                    f"year_signed={year if year is not None else 'unknown'}, "
                    f"type={contract_type or 'unknown'}, status={status or 'unknown'}. "
                    "Signing precision is year-only; no exact date is established."
                ),
                source_url=parent.evidence.source_url,
            )
            output.append(HistoricalContractEvent(
                event_id=event_id,
                player_id=parent.player_id,
                player_name=parent.player_name,
                team=team,
                position=parent.position,
                year_signed=year,
                contract_type=contract_type,
                status=status,
                years=years,
                total_value_usd=total,
                apy_usd=apy,
                guaranteed_usd=guaranteed,
                amount_earned_usd=amount_earned,
                effective_apy_usd=effective_apy,
                percent_earned=percent,
                is_active=active,
                evidence=evidence,
                data_quality_flags=tuple(dict.fromkeys(flags)),
            ))
    return tuple(output)


import sqlite3
from threading import RLock
from collections.abc import Iterable


class SQLiteContractHistoryStore:
    """Durable, idempotent storage for historical contract backfill rows."""

    def __init__(self, database_path: str) -> None:
        if not database_path:
            raise ValueError("database_path is required")
        self._lock = RLock()
        self._db = sqlite3.connect(database_path, timeout=10, check_same_thread=False)
        self._db.execute("""CREATE TABLE IF NOT EXISTS contract_history (
            record_id TEXT PRIMARY KEY, player_id TEXT NOT NULL, player_name TEXT NOT NULL,
            position TEXT NOT NULL, team TEXT NOT NULL, is_active INTEGER NOT NULL,
            year_signed INTEGER NOT NULL, years INTEGER, total_value_usd INTEGER,
            apy_usd INTEGER, guaranteed_usd INTEGER, source TEXT NOT NULL,
            evidence_status TEXT NOT NULL, retrieved_at TEXT NOT NULL, source_url TEXT,
            first_seen_at TEXT NOT NULL, last_seen_at TEXT NOT NULL,
            occurrence_count INTEGER NOT NULL CHECK (occurrence_count >= 1),
            data_quality_flags TEXT NOT NULL DEFAULT '[]',
            contract_history_json TEXT NOT NULL DEFAULT '[]'
        )""")
        columns = {row[1] for row in self._db.execute("PRAGMA table_info(contract_history)")}
        if "data_quality_flags" not in columns:
            self._db.execute(
                "ALTER TABLE contract_history ADD COLUMN data_quality_flags TEXT NOT NULL DEFAULT '[]'"
            )
        if "contract_history_json" not in columns:
            self._db.execute(
                "ALTER TABLE contract_history ADD COLUMN contract_history_json TEXT NOT NULL DEFAULT '[]'"
            )
        self._db.execute("""CREATE TABLE IF NOT EXISTS contract_events (
            event_id TEXT PRIMARY KEY, player_id TEXT NOT NULL, player_name TEXT NOT NULL,
            team TEXT NOT NULL, position TEXT NOT NULL, year_signed INTEGER,
            contract_type TEXT, status TEXT, years INTEGER, total_value_usd INTEGER,
            apy_usd INTEGER, guaranteed_usd INTEGER, amount_earned_usd INTEGER,
            effective_apy_usd INTEGER, percent_earned REAL, is_active INTEGER,
            source TEXT NOT NULL, evidence_status TEXT NOT NULL,
            retrieved_at TEXT NOT NULL, source_url TEXT, statement TEXT NOT NULL,
            data_quality_flags TEXT NOT NULL DEFAULT '[]',
            first_seen_at TEXT NOT NULL, last_seen_at TEXT NOT NULL,
            occurrence_count INTEGER NOT NULL CHECK (occurrence_count >= 1)
        )""")
        self._db.commit()

    @staticmethod
    def _timestamp(value: datetime) -> str:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("contract history timestamps must be timezone-aware")
        return value.astimezone(timezone.utc).isoformat()

    def upsert_many(
        self, records: Iterable[HistoricalContractRecord], *, seen_at: datetime
    ) -> int:
        seen = self._timestamp(seen_at)
        rows = []
        for item in records:
            retrieved = self._timestamp(item.evidence.retrieved_at)
            if not item.record_id or not item.player_id:
                raise ValueError("contract record and player IDs are required")
            rows.append((
                item.record_id, item.player_id, item.player_name, item.position,
                item.team, int(item.is_active), item.year_signed, item.years,
                item.total_value_usd, item.apy_usd, item.guaranteed_usd,
                item.evidence.source, item.evidence.status.value, retrieved,
                item.evidence.source_url, seen, seen, json.dumps(item.data_quality_flags),
                json.dumps(item.contract_history, sort_keys=True),
            ))
        with self._lock, self._db:
            self._db.executemany("""INSERT INTO contract_history
                (record_id, player_id, player_name, position, team, is_active,
                 year_signed, years, total_value_usd, apy_usd, guaranteed_usd,
                 source, evidence_status, retrieved_at, source_url, first_seen_at,
                 last_seen_at, occurrence_count, data_quality_flags, contract_history_json)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?)
                ON CONFLICT(record_id) DO UPDATE SET
                  player_name=excluded.player_name, position=excluded.position,
                  team=excluded.team, is_active=excluded.is_active,
                  years=excluded.years, total_value_usd=excluded.total_value_usd,
                  apy_usd=excluded.apy_usd, guaranteed_usd=excluded.guaranteed_usd,
                  evidence_status=excluded.evidence_status,
                  retrieved_at=excluded.retrieved_at, source_url=excluded.source_url,
                  last_seen_at=excluded.last_seen_at,
                  data_quality_flags=excluded.data_quality_flags,
                  contract_history_json=excluded.contract_history_json,
                  occurrence_count=contract_history.occurrence_count + 1""", rows)
        return len(rows)

    def upsert_events(
        self, events: Iterable[HistoricalContractEvent], *, seen_at: datetime
    ) -> int:
        seen = self._timestamp(seen_at)
        rows = []
        for item in events:
            retrieved = self._timestamp(item.evidence.retrieved_at)
            rows.append((
                item.event_id, item.player_id, item.player_name, item.team,
                item.position, item.year_signed, item.contract_type, item.status,
                item.years, item.total_value_usd, item.apy_usd,
                item.guaranteed_usd, item.amount_earned_usd,
                item.effective_apy_usd, item.percent_earned,
                None if item.is_active is None else int(item.is_active),
                item.evidence.source, item.evidence.status.value, retrieved,
                item.evidence.source_url, item.evidence.statement,
                json.dumps(item.data_quality_flags), seen, seen,
            ))
        with self._lock, self._db:
            self._db.executemany("""INSERT INTO contract_events
                (event_id, player_id, player_name, team, position, year_signed,
                 contract_type, status, years, total_value_usd, apy_usd,
                 guaranteed_usd, amount_earned_usd, effective_apy_usd,
                 percent_earned, is_active, source, evidence_status,
                 retrieved_at, source_url, statement, data_quality_flags,
                 first_seen_at, last_seen_at, occurrence_count)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1)
                ON CONFLICT(event_id) DO UPDATE SET
                  player_name=excluded.player_name, team=excluded.team,
                  position=excluded.position, status=excluded.status,
                  years=excluded.years, total_value_usd=excluded.total_value_usd,
                  apy_usd=excluded.apy_usd, guaranteed_usd=excluded.guaranteed_usd,
                  amount_earned_usd=excluded.amount_earned_usd,
                  effective_apy_usd=excluded.effective_apy_usd,
                  percent_earned=excluded.percent_earned, is_active=excluded.is_active,
                  evidence_status=excluded.evidence_status,
                  retrieved_at=excluded.retrieved_at, source_url=excluded.source_url,
                  statement=excluded.statement,
                  data_quality_flags=excluded.data_quality_flags,
                  last_seen_at=excluded.last_seen_at,
                  occurrence_count=contract_events.occurrence_count + 1""", rows)
        return len(rows)

    def list_events(self, *, limit: int = 1000) -> tuple[dict, ...]:
        if limit < 1:
            raise ValueError("limit must be positive")
        names = (
            "event_id", "player_id", "player_name", "team", "position",
            "year_signed", "contract_type", "status", "years", "total_value_usd",
            "apy_usd", "guaranteed_usd", "amount_earned_usd", "effective_apy_usd",
            "percent_earned", "is_active", "source", "evidence_status",
            "retrieved_at", "source_url", "statement", "data_quality_flags",
            "first_seen_at", "last_seen_at", "occurrence_count",
        )
        with self._lock:
            rows = self._db.execute(
                "SELECT " + ", ".join(names) +
                " FROM contract_events ORDER BY year_signed DESC, player_name LIMIT ?",
                (limit,),
            ).fetchall()
        return tuple(dict(zip(names, row)) for row in rows)

    def list_records(self, *, limit: int = 1000) -> tuple[dict, ...]:
        if limit < 1:
            raise ValueError("limit must be positive")
        names = (
            "record_id", "player_id", "player_name", "position", "team", "is_active",
            "year_signed", "years", "total_value_usd", "apy_usd", "guaranteed_usd",
            "source", "evidence_status", "retrieved_at", "source_url",
            "first_seen_at", "last_seen_at", "occurrence_count", "data_quality_flags",
            "contract_history_json",
        )
        with self._lock:
            rows = self._db.execute(
                "SELECT " + ", ".join(names) +
                " FROM contract_history ORDER BY year_signed DESC, player_name LIMIT ?",
                (limit,),
            ).fetchall()
        return tuple(dict(zip(names, row)) for row in rows)

    def close(self) -> None:
        with self._lock:
            self._db.close()


@dataclass(frozen=True)
class ContractHistoryRefresh:
    records_fetched: int
    records_stored: int
    source: str
    retrieved_at: datetime
    events_fetched: int = 0
    events_stored: int = 0


def refresh_contract_history(
    adapter: NflverseContractsAdapter,
    store: SQLiteContractHistoryStore,
) -> ContractHistoryRefresh:
    """Fetch a full historical snapshot and persist it idempotently."""
    records = adapter.fetch_records()
    if records:
        retrieved_at = max(item.evidence.retrieved_at for item in records)
    else:
        retrieved_at = adapter.clock()
    stored = store.upsert_many(records, seen_at=retrieved_at)
    events = normalize_contract_history(records)
    stored_events = store.upsert_events(events, seen_at=retrieved_at)
    return ContractHistoryRefresh(
        records_fetched=len(records),
        records_stored=stored,
        source=adapter.source_name,
        retrieved_at=retrieved_at,
        events_fetched=len(events),
        events_stored=stored_events,
    )
