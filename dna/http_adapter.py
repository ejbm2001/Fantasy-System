"""Configurable HTTPS JSON adapter for NFL provider feeds.

The adapter is provider-neutral by design: endpoint/field mappings and secrets
are injected at runtime. No vendor key or paid service is hard-coded.
"""
from __future__ import annotations

import json
from email.utils import parsedate_to_datetime
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from urllib.request import Request, urlopen

from .data_ingestion import NFLDataAdapter, RawNFLUpdate
from .models import EventKind, EvidenceStatus


Transport = Callable[[str, Mapping[str, str], float], bytes]


class ProviderRequestError(RuntimeError):
    """Sanitized provider transport failure with retry metadata."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        retry_after_seconds: float | None = None,
        retryable: bool = False,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.retry_after_seconds = retry_after_seconds
        self.retryable = retryable


def _retry_after_seconds(value: str | None) -> float | None:
    if not value:
        return None
    try:
        return max(0.0, float(value))
    except ValueError:
        try:
            retry_at = parsedate_to_datetime(value)
            if retry_at.tzinfo is None:
                retry_at = retry_at.replace(tzinfo=timezone.utc)
            return max(0.0, (retry_at - datetime.now(timezone.utc)).total_seconds())
        except (TypeError, ValueError, OverflowError):
            return None


def _https_get(url: str, headers: Mapping[str, str], timeout: float) -> bytes:
    request = Request(url, headers=dict(headers), method="GET")
    try:
        with urlopen(request, timeout=timeout) as response:
            return response.read()
    except HTTPError as exc:
        # Do not include request headers, URLs, response bodies, or credentials.
        retryable = exc.code in (408, 425, 429, 500, 502, 503, 504)
        retry_after = _retry_after_seconds(exc.headers.get("Retry-After") if exc.headers else None)
        raise ProviderRequestError(
            f"NFL provider returned HTTP {exc.code}", status_code=exc.code,
            retry_after_seconds=retry_after, retryable=retryable,
        ) from exc
    except (URLError, TimeoutError) as exc:
        # Network failures and timeouts may be transient; retry policy is bounded.
        raise ProviderRequestError(
            f"NFL provider transport failed: {type(exc).__name__}", retryable=True,
        ) from exc


def _read_path(record: object, path: tuple[str, ...]) -> object:
    current = record
    for part in path:
        if not isinstance(current, dict) or part not in current:
            raise ValueError(f"provider response is missing configured field path: {'.'.join(path)}")
        current = current[part]
    return current


@dataclass(frozen=True)
class JsonFeedConfig:
    source_name: str
    endpoint_url: str
    records_path: tuple[str, ...]
    source_record_id_path: tuple[str, ...]
    player_name_path: tuple[str, ...]
    team_path: tuple[str, ...]
    occurred_at_path: tuple[str, ...]
    statement_path: tuple[str, ...]
    event_kind: EventKind
    evidence_status: EvidenceStatus = EvidenceStatus.VERIFIED
    source_url_path: tuple[str, ...] | None = None
    auth_header: str | None = None
    since_query_parameter: str | None = None
    timeout_seconds: float = 10.0

    def __post_init__(self) -> None:
        if not self.source_name.strip():
            raise ValueError("source_name is required")
        if urlsplit(self.endpoint_url).scheme != "https":
            raise ValueError("NFL provider endpoint must use HTTPS")
        if not urlsplit(self.endpoint_url).netloc:
            raise ValueError("endpoint_url must be an absolute HTTPS URL")
        if self.timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        required_paths = (
            self.records_path, self.source_record_id_path, self.player_name_path,
            self.team_path, self.occurred_at_path, self.statement_path,
        )
        if any(not path for path in required_paths):
            raise ValueError("all required JSON field paths must be non-empty")


class JsonRestNFLAdapter(NFLDataAdapter):
    """Fetch one configured JSON feed and normalize records to RawNFLUpdate."""

    def __init__(
        self,
        config: JsonFeedConfig,
        *,
        secret: str | None = None,
        transport: Transport = _https_get,
        clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    ) -> None:
        if config.auth_header and not secret:
            raise ValueError("a runtime secret is required for the configured auth header")
        self._config = config
        self._secret = secret
        self._transport = transport
        self._clock = clock

    @property
    def source_name(self) -> str:
        return self._config.source_name

    def fetch_updates(self, *, since: datetime | None = None) -> tuple[RawNFLUpdate, ...]:
        url = self._config.endpoint_url
        if since is not None:
            if since.tzinfo is None or since.utcoffset() is None:
                raise ValueError("since must be timezone-aware")
            if self._config.since_query_parameter:
                parts = urlsplit(url)
                query = parse_qsl(parts.query, keep_blank_values=True)
                query.append((
                    self._config.since_query_parameter,
                    since.astimezone(timezone.utc).isoformat(),
                ))
                url = urlunsplit((
                    parts.scheme, parts.netloc, parts.path, urlencode(query), parts.fragment
                ))

        headers = {"Accept": "application/json"}
        if self._config.auth_header and self._secret:
            headers[self._config.auth_header] = self._secret

        payload = self._transport(url, headers, self._config.timeout_seconds)
        try:
            document = json.loads(payload)
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError("NFL provider returned invalid JSON") from exc

        records = _read_path(document, self._config.records_path)
        if not isinstance(records, list):
            raise ValueError("configured records_path must resolve to a JSON array")

        retrieved_at = self._clock()
        if retrieved_at.tzinfo is None or retrieved_at.utcoffset() is None:
            raise ValueError("adapter clock must return a timezone-aware datetime")

        updates: list[RawNFLUpdate] = []
        for index, record in enumerate(records):
            try:
                occurred_at_raw = _read_path(record, self._config.occurred_at_path)
                occurred_at = datetime.fromisoformat(str(occurred_at_raw).replace("Z", "+00:00"))
                if occurred_at.tzinfo is None or occurred_at.utcoffset() is None:
                    raise ValueError("provider event timestamp must include a timezone")
                source_url = None
                if self._config.source_url_path:
                    raw_url = _read_path(record, self._config.source_url_path)
                    source_url = str(raw_url) if raw_url else None
                updates.append(RawNFLUpdate(
                    source=self.source_name,
                    source_record_id=str(_read_path(record, self._config.source_record_id_path)),
                    kind=self._config.event_kind,
                    player_name=str(_read_path(record, self._config.player_name_path)),
                    team=str(_read_path(record, self._config.team_path)),
                    occurred_at=occurred_at,
                    retrieved_at=retrieved_at,
                    status=self._config.evidence_status,
                    statement=str(_read_path(record, self._config.statement_path)),
                    source_url=source_url,
                ))
            except (TypeError, ValueError) as exc:
                raise ValueError(f"invalid provider record at index {index}: {exc}") from exc

        return tuple(updates)
