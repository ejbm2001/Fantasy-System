"""Read-only RSS/Atom normalization and policy-gated NFL claim intake."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
import ipaddress
import socket
from email.utils import parsedate_to_datetime
from hashlib import sha256
from html import unescape
import re
from urllib.parse import urljoin, urlsplit
from xml.etree import ElementTree

import httpx

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import FeedFetchAuditRow, SourceClaimRow, SourceRegistryRow
from app.db.storyline_repositories import relate_source_claims, store_source_claim


class SourceIntakeRejected(ValueError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


class FeedParseRejected(ValueError):
    """Unsafe, oversized, or malformed feed payload."""


class FeedFetchRejected(ValueError):
    """Feed retrieval failed a source policy or network safety check."""


@dataclass(frozen=True)
class FeedItem:
    source_key: str
    publisher_name: str
    feed_url: str
    item_id: str
    title: str
    article_url: str
    author_name: str | None
    summary: str
    published_at: datetime
    captured_at: datetime
    correction_marker: str | None
    fingerprint: str


@dataclass(frozen=True)
class FeedParseBatch:
    items: tuple[FeedItem, ...]
    skipped: tuple[str, ...]


@dataclass(frozen=True)
class FeedDeduplication:
    items: tuple[FeedItem, ...]
    duplicates: tuple[FeedItem, ...]


_CORRECTIONS = (
    (re.compile(r"\bcorrection\b", re.I), "correction"),
    (re.compile(r"\bcorrected\b", re.I), "corrected"),
    (re.compile(r"\bclarification\b", re.I), "clarification"),
    (re.compile(r"\bretraction\b", re.I), "retraction"),
    (re.compile(r"\bupdated\b", re.I), "updated"),
)
_TAGS = re.compile(r"<[^>]*>")
_SPACES = re.compile(r"\s+")


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower()


def _text(element: ElementTree.Element, names: set[str]) -> str | None:
    for child in element.iter():
        if child is not element and _local(child.tag) in names:
            value = "".join(child.itertext()).strip()
            if value:
                return value
    return None


def _atom_link(element: ElementTree.Element) -> str | None:
    for child in element:
        if _local(child.tag) == "link":
            href = child.attrib.get("href")
            if href and child.attrib.get("rel", "alternate") in {"alternate", ""}:
                return href.strip()
    return None


def _timestamp(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        result = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        try:
            result = parsedate_to_datetime(value.strip())
        except (TypeError, ValueError, OverflowError):
            return None
    if result.tzinfo is None or result.utcoffset() is None:
        return None
    return result.astimezone(UTC)


def _fingerprint(source_key: str, item_id: str, article_url: str) -> str:
    return sha256("|".join((source_key.lower(), item_id.strip(), article_url.strip())).encode()).hexdigest()


def _validate_public_feed_destination(feed_url: str, resolver=socket.getaddrinfo) -> None:
    parsed = urlsplit(feed_url)
    if parsed.scheme != "https" or not parsed.hostname:
        raise FeedFetchRejected("approved feeds must use HTTPS")
    if parsed.username or parsed.password or parsed.fragment:
        raise FeedFetchRejected("feed URL contains prohibited components")
    host = parsed.hostname.rstrip(".").lower()
    try:
        literal = ipaddress.ip_address(host)
        addresses = [literal]
    except ValueError:
        try:
            records = resolver(host, parsed.port or 443, type=socket.SOCK_STREAM)
        except OSError as exc:
            raise FeedFetchRejected("feed hostname could not be resolved") from exc
        addresses = []
        for record in records:
            try:
                addresses.append(ipaddress.ip_address(record[4][0]))
            except (ValueError, IndexError, TypeError):
                raise FeedFetchRejected("feed hostname returned an invalid address") from None
    if not addresses or any(not address.is_global for address in addresses):
        raise FeedFetchRejected("feed destination must resolve only to public IP addresses")


def _record_feed_fetch_audit(
    session: Session, *, source_key: str, feed_url: str, status: str,
    started_at: datetime, http_status: int | None = None,
    payload: bytes | None = None, item_count: int = 0,
    skipped_count: int = 0, error_code: str | None = None,
) -> FeedFetchAuditRow:
    row = FeedFetchAuditRow(
        source_key=source_key, feed_url=feed_url, status=status,
        http_status=http_status,
        payload_sha256=sha256(payload).hexdigest() if payload is not None else None,
        item_count=item_count, skipped_count=skipped_count, error_code=error_code,
        started_at=started_at, completed_at=datetime.now(UTC),
    )
    session.add(row)
    session.flush()
    return row


def fetch_approved_feed(
    session: Session, *, source_key: str, feed_url: str,
    captured_at: datetime | None = None, max_bytes: int = 1_000_000,
    timeout_seconds: float = 10.0, resolver=socket.getaddrinfo,
    client: httpx.Client | None = None,
) -> FeedParseBatch:
    """Fetch one exact allowlisted HTTPS feed with bounded streaming and audited outcome."""
    source_key = source_key.strip().lower()
    source = session.scalar(select(SourceRegistryRow).where(
        SourceRegistryRow.provider_key == source_key
    ))
    if source is None:
        raise SourceIntakeRejected("unknown_source", "The source is not registered.")
    if not source.enabled:
        raise SourceIntakeRejected("source_not_approved", "The source is not approved for intake.")
    if feed_url not in (source.feed_urls or []):
        raise FeedFetchRejected("feed URL is not explicitly approved for this source")
    if not 1 <= max_bytes <= 5_000_000:
        raise FeedFetchRejected("max_bytes must be between 1 and 5000000")
    if not 1 <= timeout_seconds <= 30:
        raise FeedFetchRejected("timeout_seconds must be between 1 and 30")

    started = datetime.now(UTC)
    response_status: int | None = None
    payload: bytes | None = None
    owns_client = client is None
    http = client or httpx.Client(
        timeout=httpx.Timeout(timeout_seconds), follow_redirects=False,
        headers={"User-Agent": "DNA-FeedIntake/1.0"},
    )
    try:
        _validate_public_feed_destination(feed_url, resolver=resolver)
        with http.stream(
            "GET", feed_url, follow_redirects=False,
            headers={"Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml"},
        ) as response:
            response_status = response.status_code
            if response.status_code != 200:
                raise FeedFetchRejected(f"feed server returned HTTP {response.status_code}")
            if response.headers.get("content-encoding", "identity").lower() not in {"identity"}:
                raise FeedFetchRejected("compressed feed responses are not accepted")
            content_type = response.headers.get("content-type", "").split(";", 1)[0].strip().lower()
            if content_type and content_type not in {
                "application/rss+xml", "application/atom+xml", "application/xml",
                "text/xml", "application/rdf+xml",
            }:
                raise FeedFetchRejected("feed response has an unsupported content type")
            declared = response.headers.get("content-length")
            if declared:
                try:
                    declared_size = int(declared)
                except ValueError:
                    raise FeedFetchRejected("feed response has invalid content length") from None
                if declared_size > max_bytes:
                    raise FeedFetchRejected("feed response exceeds size limit")
            chunks: list[bytes] = []
            total = 0
            for chunk in response.iter_bytes():
                total += len(chunk)
                if total > max_bytes:
                    raise FeedFetchRejected("feed response exceeds size limit")
                chunks.append(chunk)
            payload = b"".join(chunks)
        try:
            xml_text = payload.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise FeedFetchRejected("feed response is not valid UTF-8") from exc
        captured = captured_at or datetime.now(UTC)
        if captured.tzinfo is None or captured.utcoffset() is None:
            raise FeedFetchRejected("capture timestamp must be timezone-aware")
        batch = parse_feed_xml(
            xml_text, source_key=source.provider_key, publisher_name=source.display_name,
            feed_url=feed_url, captured_at=captured, max_bytes=max_bytes,
        )
    except FeedParseRejected:
        _record_feed_fetch_audit(
            session, source_key=source.provider_key, feed_url=feed_url,
            status="failed", started_at=started, http_status=response_status,
            payload=payload, error_code="feed_parse_rejected",
        )
        raise
    except FeedFetchRejected:
        _record_feed_fetch_audit(
            session, source_key=source.provider_key, feed_url=feed_url,
            status="failed", started_at=started, http_status=response_status,
            payload=payload, error_code="feed_fetch_rejected",
        )
        raise
    except httpx.TimeoutException as exc:
        _record_feed_fetch_audit(
            session, source_key=source.provider_key, feed_url=feed_url,
            status="failed", started_at=started, http_status=response_status,
            payload=payload, error_code="timeout",
        )
        raise FeedFetchRejected("feed request timed out") from exc
    except httpx.HTTPError as exc:
        _record_feed_fetch_audit(
            session, source_key=source.provider_key, feed_url=feed_url,
            status="failed", started_at=started, http_status=response_status,
            payload=payload, error_code="http_error",
        )
        raise FeedFetchRejected("feed request failed") from exc
    finally:
        if owns_client:
            http.close()

    _record_feed_fetch_audit(
        session, source_key=source.provider_key, feed_url=feed_url,
        status="succeeded", started_at=started, http_status=response_status,
        payload=payload, item_count=len(batch.items), skipped_count=len(batch.skipped),
    )
    return batch


def parse_feed_xml(
    xml_text: str,
    *,
    source_key: str,
    publisher_name: str,
    feed_url: str,
    captured_at: datetime,
    max_bytes: int = 1_000_000,
    max_items: int = 200,
) -> FeedParseBatch:
    """Parse supplied RSS/Atom bytes. No URL is fetched and no markup is executed."""
    parsed_url = urlsplit(feed_url)
    if not source_key.strip() or not publisher_name.strip():
        raise FeedParseRejected("source key and publisher are required")
    if parsed_url.scheme not in {"http", "https"} or not parsed_url.hostname:
        raise FeedParseRejected("feed URL must be absolute HTTP(S)")
    if captured_at.tzinfo is None or captured_at.utcoffset() is None:
        raise FeedParseRejected("capture timestamp must be timezone-aware")
    if not isinstance(xml_text, str) or len(xml_text.encode("utf-8")) > max_bytes:
        raise FeedParseRejected("feed payload exceeds size limit")
    if not 1 <= max_items <= 1000:
        raise FeedParseRejected("max_items must be between 1 and 1000")
    if re.search(r"<!\s*(DOCTYPE|ENTITY)", xml_text, re.I):
        raise FeedParseRejected("DTD/entity declarations are not accepted")
    try:
        root = ElementTree.fromstring(xml_text)
    except ElementTree.ParseError as exc:
        raise FeedParseRejected("feed XML is malformed") from exc

    kind = _local(root.tag)
    if kind == "rss":
        entries = [node for node in root.iter() if _local(node.tag) == "item"]
    elif kind == "feed":
        entries = [node for node in root if _local(node.tag) == "entry"]
    else:
        raise FeedParseRejected("only RSS 2.0 and Atom 1.0 are supported")
    if len(entries) > max_items:
        raise FeedParseRejected("feed contains too many entries")

    captured = captured_at.astimezone(UTC)
    items: list[FeedItem] = []
    skipped: list[str] = []
    for index, entry in enumerate(entries):
        title = _text(entry, {"title"}) or ""
        raw_link = _atom_link(entry) if kind == "feed" else _text(entry, {"link"})
        article_url = urljoin(feed_url, raw_link or "")
        parsed_link = urlsplit(article_url)
        if parsed_link.scheme not in {"http", "https"} or not parsed_link.hostname:
            skipped.append(f"entry_{index}:invalid_or_missing_article_url")
            continue
        published = _timestamp(_text(entry, {"published", "pubdate", "updated", "date"}))
        if published is None:
            skipped.append(f"entry_{index}:missing_or_invalid_publication_time")
            continue
        if published > captured:
            skipped.append(f"entry_{index}:publication_time_after_capture")
            continue
        if not title.strip():
            skipped.append(f"entry_{index}:missing_title")
            continue

        author = _text(entry, {"creator", "author", "name"})
        raw_summary = _text(entry, {"description", "summary", "content", "encoded"}) or ""
        summary = _SPACES.sub(" ", unescape(_TAGS.sub(" ", raw_summary))).strip()[:10000]
        item_id = (_text(entry, {"guid", "id"}) or article_url).strip()
        combined = f"{title} {summary}"
        marker = next((name for pattern, name in _CORRECTIONS if pattern.search(combined)), None)
        items.append(FeedItem(
            source_key=source_key.strip().lower(),
            publisher_name=publisher_name.strip(),
            feed_url=feed_url.strip(),
            item_id=item_id,
            title=title.strip(),
            article_url=article_url,
            author_name=author.strip() if author else None,
            summary=summary,
            published_at=published,
            captured_at=captured,
            correction_marker=marker,
            fingerprint=_fingerprint(source_key, item_id, article_url),
        ))
    return FeedParseBatch(tuple(items), tuple(skipped))


def deduplicate_feed_items(items: tuple[FeedItem, ...] | list[FeedItem]) -> FeedDeduplication:
    """Remove exact same-source repeats; never merge separate publishers."""
    seen: set[str] = set()
    unique: list[FeedItem] = []
    duplicates: list[FeedItem] = []
    for item in items:
        (duplicates if item.fingerprint in seen else unique).append(item)
        seen.add(item.fingerprint)
    return FeedDeduplication(tuple(unique), tuple(duplicates))


def ingest_registered_claim(
    session: Session, *, category: str, source_key: str, publisher_name: str, **claim_fields: object
) -> SourceClaimRow:
    """Persist only when source registration, enablement, category, and publisher match."""
    category = category.strip().lower()
    source_key = source_key.strip().lower()
    if not category or not source_key:
        raise SourceIntakeRejected("missing_category_or_source", "Category and source are required.")
    source = session.scalar(select(SourceRegistryRow).where(SourceRegistryRow.provider_key == source_key))
    if source is None:
        raise SourceIntakeRejected("unknown_source", "The source is not registered.")
    if not source.enabled:
        raise SourceIntakeRejected("source_not_approved", "The source is not approved for intake.")
    supported = {str(value).strip().lower() for value in source.supported_categories}
    if category not in supported:
        raise SourceIntakeRejected("category_not_approved", f"Source is not approved for {category}.")
    if publisher_name.strip().casefold() != source.display_name.strip().casefold():
        raise SourceIntakeRejected("publisher_mismatch", "Publisher does not match registered identity.")
    metadata = claim_fields.pop("metadata_json", {})
    if not isinstance(metadata, dict):
        raise SourceIntakeRejected("invalid_metadata", "Claim metadata must be an object.")
    metadata = {**metadata, "intake_category": category}
    return store_source_claim(
        session, source_key=source_key, publisher_name=source.display_name,
        metadata_json=metadata, **claim_fields
    )


def ingest_feed_item_as_claim(
    session: Session,
    item: FeedItem,
    *,
    category: str,
    subject_type: str,
    subject_id: str,
    claim_type: str,
    evidence_class: str = "reported_fact",
    correction_of_claim_id: str | None = None,
    republished_from_claim_id: str | None = None,
) -> SourceClaimRow:
    """Persist a reviewed item; claim classification and relation targets are explicit."""
    if correction_of_claim_id and not item.correction_marker:
        raise SourceIntakeRejected("correction_marker_missing", "No correction marker supports this link.")
    if correction_of_claim_id and republished_from_claim_id:
        raise SourceIntakeRejected("conflicting_relations", "Cannot be correction and republication.")
    if correction_of_claim_id:
        evidence_class = "correction"
    # Check the durable claim ledger, not just this poll's in-memory batch.
    # The source key is part of the fingerprint, so syndication by another
    # publisher remains a separate attributed claim.
    existing = session.scalar(
        select(SourceClaimRow).where(
            SourceClaimRow.source_key == item.source_key,
            SourceClaimRow.metadata_json["feed_item_fingerprint"].as_string() == item.fingerprint,
        )
    )
    if existing is not None:
        if correction_of_claim_id:
            relate_source_claims(
                session, claim_id=existing.id,
                related_claim_id=correction_of_claim_id, relation_type="corrects",
            )
        if republished_from_claim_id:
            relate_source_claims(
                session, claim_id=existing.id,
                related_claim_id=republished_from_claim_id, relation_type="republishes",
            )
        return existing

    metadata = {
        "intake_method": "rss_atom",
        "feed_url": item.feed_url,
        "feed_item_id": item.item_id,
        "feed_item_fingerprint": item.fingerprint,
        "feed_title": item.title,
        "feed_summary": item.summary,
        "correction_marker": item.correction_marker,
    }
    claim = ingest_registered_claim(
        session, category=category, source_key=item.source_key,
        publisher_name=item.publisher_name, publisher_url=item.article_url,
        author_name=item.author_name, subject_type=subject_type, subject_id=subject_id,
        claim_type=claim_type, evidence_class=evidence_class,
        claim_text=item.title + (f" — {item.summary}" if item.summary else ""),
        published_at=item.published_at, captured_at=item.captured_at,
        correction_of_id=correction_of_claim_id, metadata_json=metadata,
    )
    if correction_of_claim_id:
        relate_source_claims(session, claim_id=claim.id,
            related_claim_id=correction_of_claim_id, relation_type="corrects")
    if republished_from_claim_id:
        relate_source_claims(session, claim_id=claim.id,
            related_claim_id=republished_from_claim_id, relation_type="republishes")
    return claim



def configure_registered_source_feeds(
    session: Session, *, source_key: str, feed_urls: list[str],
) -> SourceRegistryRow:
    """Replace a publisher's explicit feed allowlist; operator authorization belongs at the API."""
    source_key = source_key.strip().lower()
    source = session.scalar(select(SourceRegistryRow).where(
        SourceRegistryRow.provider_key == source_key
    ))
    if source is None:
        raise SourceIntakeRejected("unknown_source", "The source is not registered.")
    if source.source_type.strip().lower() not in {"publisher", "news_agency"}:
        raise SourceIntakeRejected("unsupported_source_type", "Only publisher sources can register RSS/Atom feeds.")
    if len(feed_urls) > 10:
        raise SourceIntakeRejected("too_many_feeds", "A source may register at most 10 feed URLs.")
    normalized: list[str] = []
    for value in feed_urls:
        if not isinstance(value, str) or not value.strip():
            raise SourceIntakeRejected("invalid_feed_url", "Feed URLs must be non-empty strings.")
        candidate = value.strip()
        parsed = urlsplit(candidate)
        if (
            parsed.scheme != "https" or not parsed.hostname
            or parsed.username or parsed.password or parsed.fragment or parsed.query
        ):
            raise SourceIntakeRejected(
                "invalid_feed_url",
                "Feed URLs must be HTTPS URLs without credentials, query strings, or fragments.",
            )
        if len(candidate) > 1000:
            raise SourceIntakeRejected("invalid_feed_url", "Feed URL exceeds the maximum length.")
        if candidate in normalized:
            raise SourceIntakeRejected("duplicate_feed_url", "Feed URL list contains duplicates.")
        normalized.append(candidate)
    source.feed_urls = normalized
    session.flush()
    return source


def poll_registered_source_feeds(
    session: Session, *, source_key: str, max_feeds: int = 3,
    client: httpx.Client | None = None, resolver=socket.getaddrinfo,
) -> dict:
    """Poll a bounded set of approved feeds and return review candidates, never auto-create claims."""
    source_key = source_key.strip().lower()
    source = session.scalar(select(SourceRegistryRow).where(
        SourceRegistryRow.provider_key == source_key
    ))
    if source is None:
        raise SourceIntakeRejected("unknown_source", "The source is not registered.")
    if not source.enabled:
        raise SourceIntakeRejected("source_not_approved", "The source is not approved for intake.")
    if not 1 <= max_feeds <= 5:
        raise SourceIntakeRejected("invalid_poll_limit", "max_feeds must be between 1 and 5.")
    feed_urls = list(source.feed_urls or [])[:max_feeds]
    if not feed_urls:
        raise SourceIntakeRejected("no_feeds_configured", "No approved feed URLs are configured.")
    feed_results: list[dict] = []
    all_items: list[FeedItem] = []
    for feed_url in feed_urls:
        try:
            batch = fetch_approved_feed(
                session, source_key=source_key, feed_url=feed_url,
                client=client, resolver=resolver,
            )
            all_items.extend(batch.items)
            feed_results.append({
                "feed_url": feed_url, "status": "succeeded",
                "item_count": len(batch.items), "skipped_count": len(batch.skipped),
                "skipped_reasons": list(batch.skipped),
            })
        except (FeedFetchRejected, FeedParseRejected):
            feed_results.append({
                "feed_url": feed_url, "status": "failed",
                "error": "Feed retrieval or parsing failed; inspect the retrieval audit.",
            })
    deduped = deduplicate_feed_items(all_items)
    return {
        "source_key": source_key,
        "status": "completed_with_errors" if any(x["status"] == "failed" for x in feed_results) else "completed",
        "feeds_checked": len(feed_results),
        "feeds_succeeded": sum(x["status"] == "succeeded" for x in feed_results),
        "feeds_failed": sum(x["status"] == "failed" for x in feed_results),
        "duplicate_items_removed": len(deduped.duplicates),
        "review_candidates": [
            {
                "source_key": item.source_key, "publisher_name": item.publisher_name,
                "feed_url": item.feed_url, "item_id": item.item_id,
                "title": item.title, "article_url": item.article_url,
                "author_name": item.author_name, "summary": item.summary,
                "published_at": item.published_at.isoformat(),
                "captured_at": item.captured_at.isoformat(),
                "correction_marker": item.correction_marker,
                "fingerprint": item.fingerprint,
                "review_required": True,
            }
            for item in deduped.items
        ],
        "feeds": feed_results,
        "claim_persistence": "not_performed_requires_human_classification",
    }
