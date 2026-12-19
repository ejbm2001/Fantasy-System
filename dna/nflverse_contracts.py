"""Historical NFL contract backfill adapter for nflverse's OverTheCap dataset.

The feed is historical and year-granular. It is intentionally kept separate
from timestamped live contract events: a year_signed field is not an exact
signing date and must never be converted into one.
"""
from __future__ import annotations

import csv
import io
import math
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone

from .http_adapter import Transport, _https_get
from .models import EvidenceRecord, EvidenceStatus

NFLVERSE_CONTRACTS_URL = (
    "https://github.com/nflverse/nflverse-data/releases/download/"
    "contracts/historical_contracts.csv"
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


def _parse_bool(value: str) -> bool:
    normalized = value.strip().casefold()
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
            NFLVERSE_CONTRACTS_URL, {"Accept": "text/csv"}, self.timeout_seconds
        )
        try:
            text = payload.decode("utf-8-sig")
            reader = csv.DictReader(io.StringIO(text))
        except (UnicodeDecodeError, csv.Error) as exc:
            raise ValueError("nflverse contracts response is not valid UTF-8 CSV") from exc

        columns = set(reader.fieldnames or ())
        missing = REQUIRED_COLUMNS - columns
        if missing:
            raise ValueError(
                "nflverse contracts CSV is missing required columns: "
                + ", ".join(sorted(missing))
            )

        rows: list[HistoricalContractRecord] = []
        seen: set[str] = set()
        for index, row in enumerate(reader):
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
                if year_signed is None or year_signed < 1900 or year_signed > retrieved_at.year + 1:
                    raise ValueError("year_signed is outside the supported range")
                years = _optional_int(row["years"], "years")
                if years is not None and years == 0:
                    raise ValueError("years must be positive when supplied")
                value = _millions_to_usd(row["value"], "value")
                apy = _millions_to_usd(row["apy"], "apy")
                guaranteed = _millions_to_usd(row["guaranteed"], "guaranteed")
                if value is not None and guaranteed is not None and guaranteed > value:
                    raise ValueError("guaranteed value exceeds total contract value")
                evidence = EvidenceRecord(
                    evidence_id=f"nflverse-contract-{record_id}",
                    status=EvidenceStatus.INFERRED,
                    source=SOURCE_NAME,
                    retrieved_at=retrieved_at,
                    statement=(
                        f"Historical contract dataset record for {name} ({team}), "
                        f"signed year {year_signed}; values are dataset-reported."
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
                ))
                seen.add(record_id)
            except (KeyError, TypeError, ValueError) as exc:
                raise ValueError(f"invalid nflverse contract row {index}: {exc}") from exc
        return tuple(rows)
