"""Read-only ESPN public NFL transaction feed adapter.

ESPN's public endpoint is undocumented and may change without notice. This
adapter marks every record INFERRED, validates the observed response shape,
and never treats a partial page as a complete transaction history.
"""
from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
import json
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
    evidence: EvidenceRecord


@dataclass(frozen=True)
class TransactionFeedResult:
    transactions: tuple[NFLTransaction, ...]
    reported_count: int
    complete: bool
    duplicates_ignored: int
    rejected: tuple[str, ...]


class ESPNTransactionAdapter:
    """Fetch and normalize one ESPN transaction page with explicit completeness."""

    source_name = SOURCE_NAME

    def __init__(
        self,
        *,
        transport: Callable[[str, float], str] = _https_get,
        clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
        timeout_seconds: float = 15.0,
    ) -> None:
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        self.transport = transport
        self.clock = clock
        self.timeout_seconds = timeout_seconds

    def fetch_transactions(self) -> TransactionFeedResult:
        try:
            raw = self.transport(ESPN_TRANSACTIONS_URL, self.timeout_seconds)
            document = json.loads(raw)
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise TransactionFeedError("ESPN transaction request or JSON parsing failed") from exc
        if not isinstance(document, Mapping):
            raise TransactionFeedError("ESPN transaction payload root must be an object")
        rows = document.get("transactions")
        if not isinstance(rows, list):
            raise TransactionFeedError("ESPN transaction array is missing")
        reported = document.get("count", len(rows))
        if isinstance(reported, bool) or not isinstance(reported, int) or reported < 0:
            raise TransactionFeedError("ESPN reported transaction count is invalid")
        retrieved_at = self.clock()
        if retrieved_at.tzinfo is None or retrieved_at.utcoffset() is None:
            raise ValueError("adapter clock must be timezone-aware")
        retrieved_at = retrieved_at.astimezone(timezone.utc)

        output: list[NFLTransaction] = []
        rejected: list[str] = []
        seen: set[str] = set()
        duplicates = 0
        for index, row in enumerate(rows):
            try:
                if not isinstance(row, Mapping):
                    raise ValueError("transaction row must be an object")
                record_id = self._required_text(row.get("id"), "id")
                if record_id in seen:
                    duplicates += 1
                    continue
                raw_date = self._required_text(row.get("date"), "date")
                occurred_at = datetime.fromisoformat(raw_date.replace("Z", "+00:00"))
                if occurred_at.tzinfo is None or occurred_at.utcoffset() is None:
                    raise ValueError("date must include a timezone")
                description = self._required_text(row.get("description"), "description")
                team_obj = row.get("team")
                if not isinstance(team_obj, Mapping):
                    raise ValueError("team must be an object")
                team = self._required_text(team_obj.get("abbreviation"), "team.abbreviation")
                transaction_type = self._required_text(row.get("type"), "type")
                evidence = EvidenceRecord(
                    evidence_id=f"espn-transaction-{record_id}",
                    status=EvidenceStatus.INFERRED,
                    source=SOURCE_NAME,
                    retrieved_at=retrieved_at,
                    statement=(
                        f"ESPN public transaction record {record_id}: "
                        f"{description} ({team}, {transaction_type})."
                    ),
                    source_url=ESPN_TRANSACTIONS_URL,
                )
                output.append(NFLTransaction(
                    record_id=record_id,
                    occurred_at=occurred_at.astimezone(timezone.utc),
                    retrieved_at=retrieved_at,
                    description=description,
                    team=team,
                    transaction_type=transaction_type,
                    evidence=evidence,
                ))
                seen.add(record_id)
            except (TypeError, ValueError) as exc:
                rejected.append(f"record[{index}]: {exc}")
        # The endpoint is paginated. Never call a single page complete if the
        # provider says more records exist than this response contains.
        complete = reported <= len(rows) and not rejected
        return TransactionFeedResult(
            transactions=tuple(output),
            reported_count=reported,
            complete=complete,
            duplicates_ignored=duplicates,
            rejected=tuple(rejected),
        )

    @staticmethod
    def _required_text(value: object, field: str) -> str:
        if not isinstance(value, (str, int)) or isinstance(value, bool):
            raise ValueError(f"{field} must be text or integer")
        result = str(value).strip()
        if not result:
            raise ValueError(f"{field} cannot be empty")
        return result
