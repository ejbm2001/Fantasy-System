"""SportsDataIO NFL endpoint definitions layered over the safe JSON adapter.

Field mappings remain explicit inputs because vendor response schemas can vary
by feed/version and must be contract-tested against an authorized account.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from urllib.parse import urlsplit

from ..http_adapter import JsonFeedConfig, JsonRestNFLAdapter
from ..models import EventKind, EvidenceStatus
from ..reliability import RetryPolicy, retrying_transport
from time import sleep as _sleep


@dataclass(frozen=True)
class SportsDataIOEndpoints:
    """Documented NFL feed URLs; this class does not imply subscription access."""

    api_root: str = "https://api.sportsdata.io/v3/nfl"

    def __post_init__(self) -> None:
        parts = urlsplit(self.api_root)
        if parts.scheme != "https" or not parts.netloc:
            raise ValueError("SportsDataIO API root must be an absolute HTTPS URL")

    def injuries(self, season: str, week: int) -> str:
        if not season.strip() or week < 0:
            raise ValueError("season is required and week cannot be negative")
        return f"{self.api_root}/stats/json/Injuries/{season}/{week}"

    def depth_charts_all(self) -> str:
        return f"{self.api_root}/scores/json/DepthChartsAll"

    def transactions_by_date(self, on_date: date) -> str:
        return f"{self.api_root}/scores/json/TransactionsByDate/{on_date.isoformat()}"


def build_sportsdataio_adapter(
    *,
    endpoint_url: str,
    event_kind: EventKind,
    records_path: tuple[str, ...],
    source_record_id_path: tuple[str, ...],
    player_name_path: tuple[str, ...],
    team_path: tuple[str, ...],
    occurred_at_path: tuple[str, ...],
    statement_path: tuple[str, ...],
    secret: str,
    source_url_path: tuple[str, ...] | None = None,
    transport=None,
    clock=None,
    retry_policy: RetryPolicy = RetryPolicy(),
    sleep=_sleep,
) -> JsonRestNFLAdapter:
    """Build an adapter using SportsDataIO's documented key header.

    The key is supplied at runtime and never embedded in a URL or source file.
    JSON field paths must be confirmed against the licensed feed's data
    dictionary/sample response before this adapter is enabled in production.
    """
    config = JsonFeedConfig(
        source_name="sportsdataio",
        endpoint_url=endpoint_url,
        records_path=records_path,
        source_record_id_path=source_record_id_path,
        player_name_path=player_name_path,
        team_path=team_path,
        occurred_at_path=occurred_at_path,
        statement_path=statement_path,
        source_url_path=source_url_path,
        event_kind=event_kind,
        evidence_status=EvidenceStatus.VERIFIED,
        auth_header="Ocp-Apim-Subscription-Key",
    )
    kwargs = {}
    base_transport = transport
    if base_transport is None:
        from ..http_adapter import _https_get
        base_transport = _https_get
    kwargs["transport"] = retrying_transport(
        base_transport, policy=retry_policy, sleep=sleep,
    )
    if clock is not None:
        kwargs["clock"] = clock
    return JsonRestNFLAdapter(config, secret=secret, **kwargs)
