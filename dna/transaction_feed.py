"""Read-only ESPN public NFL transaction feed adapter.

The ESPN endpoint is undocumented and has no stable transaction IDs or
transaction-type field in the observed payload. This adapter derives a stable
record key from source text and classifies descriptions conservatively; both
are explicitly inferred. It fetches every reported page and fails closed if
pagination or row coverage is incomplete.
"""
from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256
import json
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from .models import EvidenceRecord, EvidenceStatus

ESPN_TRANSACTIONS_URL = (
    "https://site.api.espn.com/apis/site/v2/sports/football/nfl/transactions"
)
SOURCE_NAME = "espn-public-nfl-transactions"


class TransactionFeedError(RuntimeError):
    """Raised when the public transaction response cannot be trusted."""


def _https_get(url: str, timeout: float) -> str:
    request = Request(url, headers={
        "Accept": "application/json",
        "User-Agent": "DNA-Fantasy-Intelligence/0.1",
    })
    with urlopen(request, timeout=timeout) as response:
        if response.status != 200:
            raise TransactionFeedError(f"ESPN returned HTTP {response.status}")
        return response.read().decode("utf-8")


@dataclass(frozen=True)
class NFLTransaction:
    record_id: str
    occurred_at: datetime
    retrieved_at: datetime
    description: str
    team: str
    transaction_type: str
    description_missing: bool
    evidence: EvidenceRecord


@dataclass(frozen=True)
class TransactionFeedResult:
    transactions: tuple[NFLTransaction, ...]
    reported_count: int
    complete: bool
    duplicates_ignored: int
    rejected: tuple[str, ...]
    retrieved_at: datetime
    pages_retrieved: int = 1
    page_count: int = 1


class ESPNTransactionAdapter:
    """Fetch all reported ESPN transaction pages with schema and coverage checks."""

    source_name = SOURCE_NAME
    page_limit = 500
    max_pages = 100

    def __init__(
        self,
        *,
        transport: Callable[[str, float], str] = _https_get,
        clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
        timeout_seconds: float = 20.0,
    ) -> None:
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        self.transport = transport
        self.clock = clock
        self.timeout_seconds = timeout_seconds

    def fetch_transactions(self) -> TransactionFeedResult:
        retrieved_at = self.clock()
        if retrieved_at.tzinfo is None or retrieved_at.utcoffset() is None:
            raise ValueError("adapter clock must be timezone-aware")
        retrieved_at = retrieved_at.astimezone(timezone.utc)

        output: list[NFLTransaction] = []
        rejected: list[str] = []
        seen: set[str] = set()
        duplicates = 0
        raw_count = 0
        reported_count: int | None = None
        expected_pages: int | None = None
        pages_retrieved = 0

        for page in range(1, self.max_pages + 1):
            url = ESPN_TRANSACTIONS_URL + "?" + urlencode({
                "limit": self.page_limit, "page": page,
            })
            try:
                document = json.loads(self.transport(url, self.timeout_seconds))
            except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise TransactionFeedError(
                    f"ESPN transaction request or JSON parsing failed on page {page}"
                ) from exc
            if not isinstance(document, Mapping):
                raise TransactionFeedError("ESPN transaction payload root must be an object")
            rows = document.get("transactions")
            if not isinstance(rows, list):
                raise TransactionFeedError("ESPN transaction array is missing")
            total = self._positive_int(document.get("count", len(rows)), "count", allow_zero=True)
            page_count = self._positive_int(document.get("pageCount", 1), "pageCount")
            page_index = self._positive_int(document.get("pageIndex", page), "pageIndex")
            if page_index != page:
                raise TransactionFeedError(
                    f"ESPN pagination mismatch: requested page {page}, received {page_index}"
                )
            if page_count > self.max_pages:
                raise TransactionFeedError("ESPN transaction feed exceeds configured page safety limit")
            if reported_count is None:
                reported_count = total
                expected_pages = page_count
            elif total != reported_count or page_count != expected_pages:
                raise TransactionFeedError("ESPN pagination metadata changed during retrieval")
            pages_retrieved += 1
            raw_count += len(rows)

            for index, row in enumerate(rows):
                try:
                    if not isinstance(row, Mapping):
                        raise ValueError("transaction row must be an object")
                    raw_date = self._required_text(row.get("date"), "date")
                    occurred_at = datetime.fromisoformat(raw_date.replace("Z", "+00:00"))
                    if occurred_at.tzinfo is None or occurred_at.utcoffset() is None:
                        raise ValueError("date must include a timezone")
                    raw_description = row.get("description")
                    description = "" if raw_description is None else str(raw_description).strip()
                    description_missing = not description
                    team_obj = row.get("team")
                    if not isinstance(team_obj, Mapping):
                        raise ValueError("team must be an object")
                    team = self._required_text(team_obj.get("abbreviation"), "team.abbreviation")
                    # ESPN's observed public response has no transaction ID or
                    # type field. Hash the exact date/team/description tuple.
                    record_id = "espn-tx-" + sha256(
                        "\x1f".join((occurred_at.isoformat(), team, description)).encode("utf-8")
                    ).hexdigest()[:24]
                    if record_id in seen:
                        duplicates += 1
                        continue
                    transaction_type = self._classify(description)
                    statement = (
                        f"ESPN public transaction description for {team}: "
                        f"{transaction_type}; source text is retained as the event description."
                        if description else
                        f"ESPN public transaction record for {team}; no description was supplied."
                    )
                    evidence = EvidenceRecord(
                        evidence_id=record_id,
                        status=EvidenceStatus.INFERRED,
                        source=SOURCE_NAME,
                        retrieved_at=retrieved_at,
                        statement=statement,
                        source_url=ESPN_TRANSACTIONS_URL,
                    )
                    output.append(NFLTransaction(
                        record_id=record_id,
                        occurred_at=occurred_at.astimezone(timezone.utc),
                        retrieved_at=retrieved_at,
                        description=description,
                        team=team,
                        transaction_type=transaction_type,
                        description_missing=description_missing,
                        evidence=evidence,
                    ))
                    seen.add(record_id)
                except (TypeError, ValueError) as exc:
                    rejected.append(f"page[{page}].record[{index}]: {exc}")

            if page >= page_count:
                break

        if reported_count is None or expected_pages is None:
            raise TransactionFeedError("ESPN transaction feed returned no page metadata")
        complete = (
            pages_retrieved == expected_pages
            and raw_count == reported_count
            and not rejected
        )
        return TransactionFeedResult(
            transactions=tuple(output),
            reported_count=reported_count,
            complete=complete,
            duplicates_ignored=duplicates,
            rejected=tuple(rejected),
            retrieved_at=retrieved_at,
            pages_retrieved=pages_retrieved,
            page_count=expected_pages,
        )

    @staticmethod
    def _required_text(value: object, field: str) -> str:
        if not isinstance(value, (str, int)) or isinstance(value, bool):
            raise ValueError(f"{field} must be text or integer")
        result = str(value).strip()
        if not result:
            raise ValueError(f"{field} cannot be empty")
        return result

    @staticmethod
    def _positive_int(value: object, field: str, *, allow_zero: bool = False) -> int:
        if isinstance(value, bool):
            raise TransactionFeedError(f"ESPN {field} is invalid")
        try:
            result = int(value)
        except (TypeError, ValueError) as exc:
            raise TransactionFeedError(f"ESPN {field} is invalid") from exc
        if result < (0 if allow_zero else 1):
            raise TransactionFeedError(f"ESPN {field} is outside valid range")
        return result

    @staticmethod
    def _classify(description: str) -> str:
        text = description.casefold()
        rules = (
            (("traded", "trade"), "trade"),
            (("injured reserve", "injured list", "placed on ir"), "injured_reserve"),
            (("activated", "activated from ir"), "activation"),
            (("waived", "waiver"), "waiver"),
            (("released", "release"), "release"),
            (("signed", "re-signed", "resigned"), "signing"),
            (("practice squad",), "practice_squad"),
            (("suspended",), "suspension"),
            (("retired",), "retirement"),
        )
        for needles, category in rules:
            if any(needle in text for needle in needles):
                return category
        return "unclassified"
