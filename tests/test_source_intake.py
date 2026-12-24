from datetime import UTC, datetime
from xml.sax.saxutils import escape

import pytest
import httpx
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.db.base import Base
from app.db.models import FeedFetchAuditRow, SourceClaimRelationRow, SourceClaimRow, SourceRegistryRow
from app.services.source_intake import (
    FeedParseRejected,
    SourceIntakeRejected,
    deduplicate_feed_items,
    ingest_feed_item_as_claim,
    ingest_registered_claim,
    fetch_approved_feed,
    poll_registered_source_feeds,
    FeedFetchRejected,
    parse_feed_xml,
)


@pytest.fixture
def session():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add(SourceRegistryRow(
            provider_key="approved-outlet",
            display_name="Approved Outlet",
            source_type="publisher",
            supported_categories=["injury", "roster"],
            feed_urls=["https://example.com/rss.xml"],
            enabled=False,
        ))
        db.commit()
        yield db
        db.rollback()
    engine.dispose()


def claim_args(**overrides):
    now = datetime(2026, 12, 18, 12, tzinfo=UTC)
    values = {
        "category": "roster",
        "source_key": "approved-outlet",
        "publisher_name": "Approved Outlet",
        "publisher_url": "https://example.com/story/1",
        "author_name": "Reporter",
        "subject_type": "team",
        "subject_id": "nfl_team:kc",
        "claim_type": "depth_chart",
        "evidence_class": "reported_fact",
        "claim_text": "The team changed its starting lineup.",
        "published_at": now,
        "captured_at": now,
    }
    values.update(overrides)
    return values


def approve_source(session):
    source = session.scalar(select(SourceRegistryRow).where(
        SourceRegistryRow.provider_key == "approved-outlet"
    ))
    source.enabled = True
    session.flush()


def rss(title="Chiefs update", guid="story-1", link="/story/1"):
    return f"""<?xml version="1.0"?>
    <rss version="2.0"><channel><title>Approved Outlet</title>
      <item><title>{escape(title)}</title><link>{escape(link)}</link>
        <guid>{escape(guid)}</guid><pubDate>Fri, 18 Dec 2026 11:00:00 GMT</pubDate>
        <author>Reporter</author><description><![CDATA[Team news summary.]]></description>
      </item>
    </channel></rss>"""


def parse_one(xml=None, source_key="approved-outlet", publisher="Approved Outlet"):
    return parse_feed_xml(
        xml or rss(),
        source_key=source_key,
        publisher_name=publisher,
        feed_url="https://example.com/rss.xml",
        captured_at=datetime(2026, 12, 18, 12, tzinfo=UTC),
    ).items[0]


def test_disabled_source_is_rejected(session):
    with pytest.raises(SourceIntakeRejected) as error:
        ingest_registered_claim(session, **claim_args())
    assert error.value.code == "source_not_approved"
    assert session.scalar(select(SourceClaimRow)) is None


def test_unknown_source_is_rejected(session):
    with pytest.raises(SourceIntakeRejected) as error:
        ingest_registered_claim(session, **claim_args(source_key="not-registered"))
    assert error.value.code == "unknown_source"


def test_unsupported_category_is_rejected(session):
    approve_source(session)
    with pytest.raises(SourceIntakeRejected) as error:
        ingest_registered_claim(session, **claim_args(category="gambling"))
    assert error.value.code == "category_not_approved"


def test_publisher_mismatch_is_rejected(session):
    approve_source(session)
    with pytest.raises(SourceIntakeRejected) as error:
        ingest_registered_claim(session, **claim_args(publisher_name="Impersonated Outlet"))
    assert error.value.code == "publisher_mismatch"


def test_approved_source_claim_is_ingested_with_category_provenance(session):
    approve_source(session)
    claim = ingest_registered_claim(
        session, **claim_args(metadata_json={"editorial_section": "NFL"})
    )
    assert claim.source_key == "approved-outlet"
    assert claim.publisher_name == "Approved Outlet"
    assert claim.metadata_json == {
        "editorial_section": "NFL",
        "intake_category": "roster",
    }


def test_metadata_must_be_an_object(session):
    approve_source(session)
    with pytest.raises(SourceIntakeRejected) as error:
        ingest_registered_claim(session, **claim_args(metadata_json=["not", "an", "object"]))
    assert error.value.code == "invalid_metadata"


def test_approved_feed_fetches_with_bounded_streaming_and_capture_time(session):
    approve_source(session)
    transport = httpx.MockTransport(lambda request: httpx.Response(200,
        headers={"content-type": "application/rss+xml"}, content=rss().encode("utf-8")))
    with httpx.Client(transport=transport) as client:
        batch = fetch_approved_feed(session, source_key="approved-outlet",
            feed_url="https://example.com/rss.xml",
            captured_at=datetime(2026, 12, 18, 12, tzinfo=UTC),
            resolver=lambda *a, **k: [(None, None, None, None, ("93.184.216.34", 443))], client=client)
    assert len(batch.items) == 1
    assert batch.items[0].captured_at == datetime(2026, 12, 18, 12, tzinfo=UTC)
    audit = session.scalar(select(FeedFetchAuditRow))
    assert audit.status == "succeeded"
    assert audit.item_count == 1
    assert audit.payload_sha256


def test_feed_fetch_rejects_unapproved_url(session):
    approve_source(session)
    with pytest.raises(FeedFetchRejected, match="not explicitly approved"):
        fetch_approved_feed(session, source_key="approved-outlet",
            feed_url="https://attacker.example/rss.xml",
            resolver=lambda *a, **k: [(None, None, None, None, ("93.184.216.34", 443))])


def test_feed_fetch_rejects_private_dns_destination(session):
    approve_source(session)
    with pytest.raises(FeedFetchRejected, match="public IP"):
        fetch_approved_feed(session, source_key="approved-outlet",
            feed_url="https://example.com/rss.xml",
            resolver=lambda *a, **k: [(None, None, None, None, ("127.0.0.1", 443))])


def test_feed_fetch_rejects_redirect(session):
    approve_source(session)
    transport = httpx.MockTransport(lambda request: httpx.Response(302, headers={"location": "https://other.example/feed"}))
    with httpx.Client(transport=transport) as client:
        with pytest.raises(FeedFetchRejected, match="HTTP 302"):
            fetch_approved_feed(session, source_key="approved-outlet",
                feed_url="https://example.com/rss.xml",
                resolver=lambda *a, **k: [(None, None, None, None, ("93.184.216.34", 443))], client=client)


def test_failed_feed_fetch_is_recorded_in_append_only_audit(session):
    approve_source(session)
    transport = httpx.MockTransport(lambda request: httpx.Response(503))
    with httpx.Client(transport=transport, follow_redirects=True) as client:
        with pytest.raises(FeedFetchRejected, match="HTTP 503"):
            fetch_approved_feed(session, source_key="approved-outlet",
                feed_url="https://example.com/rss.xml",
                resolver=lambda *a, **k: [(None, None, None, None, ("93.184.216.34", 443))],
                client=client)
    audit = session.scalar(select(FeedFetchAuditRow))
    assert audit.status == "failed"
    assert audit.http_status == 503
    assert audit.error_code == "feed_fetch_rejected"


def test_feed_fetch_rejects_oversized_response(session):
    approve_source(session)
    transport = httpx.MockTransport(lambda request: httpx.Response(200,
        headers={"content-type": "application/rss+xml"}, content=b"x" * 100))
    with httpx.Client(transport=transport) as client:
        with pytest.raises(FeedFetchRejected, match="size limit"):
            fetch_approved_feed(session, source_key="approved-outlet",
                feed_url="https://example.com/rss.xml", max_bytes=50,
                resolver=lambda *a, **k: [(None, None, None, None, ("93.184.216.34", 443))], client=client)

def test_rss_parses_source_author_link_and_times():
    item = parse_one()
    assert item.publisher_name == "Approved Outlet"
    assert item.author_name == "Reporter"
    assert item.article_url == "https://example.com/story/1"
    assert item.published_at == datetime(2026, 12, 18, 11, tzinfo=UTC)
    assert item.summary == "Team news summary."


def test_atom_is_supported():
    xml = """<feed xmlns="http://www.w3.org/2005/Atom">
      <entry><title>QB update</title><id>tag:example.com,2026:2</id>
        <link href="https://example.com/qb" rel="alternate"/>
        <published>2026-12-18T11:00:00Z</published>
        <author><name>Beat Writer</name></author><summary>QB practice report.</summary>
      </entry></feed>"""
    batch = parse_feed_xml(
        xml, source_key="approved-outlet", publisher_name="Approved Outlet",
        feed_url="https://example.com/atom.xml",
        captured_at=datetime(2026, 12, 18, 12, tzinfo=UTC),
    )
    assert len(batch.items) == 1
    assert batch.items[0].author_name == "Beat Writer"
    assert batch.items[0].item_id == "tag:example.com,2026:2"


def test_dtd_and_entity_declarations_are_rejected():
    with pytest.raises(FeedParseRejected, match="DTD"):
        parse_feed_xml(
            '<!DOCTYPE x [<!ENTITY e "x">]><rss><channel/></rss>',
            source_key="x", publisher_name="X", feed_url="https://example.com/feed",
            captured_at=datetime.now(UTC),
        )


def test_missing_publication_timestamp_is_reported_not_fabricated():
    xml = "<rss><channel><item><title>No date</title><link>https://example.com/a</link></item></channel></rss>"
    batch = parse_feed_xml(
        xml, source_key="approved-outlet", publisher_name="Approved Outlet",
        feed_url="https://example.com/rss.xml",
        captured_at=datetime(2026, 12, 18, 12, tzinfo=UTC),
    )
    assert batch.items == ()
    assert batch.skipped == ("entry_0:missing_or_invalid_publication_time",)


def test_exact_duplicates_removed_but_other_publishers_kept():
    first = parse_one()
    duplicate = parse_one()
    other = parse_one(
        rss("Different publisher copy", "other-guid", "/copy"),
        source_key="other-outlet", publisher="Other Outlet",
    )
    result = deduplicate_feed_items([first, duplicate, other])
    assert result.items == (first, other)
    assert result.duplicates == (duplicate,)


def test_feed_ingestion_is_idempotent_across_repeated_polls(session):
    approve_source(session)
    item = parse_one()
    first = ingest_feed_item_as_claim(
        session, item, category="roster", subject_type="team",
        subject_id="nfl_team:kc", claim_type="depth_chart",
    )
    second = ingest_feed_item_as_claim(
        session, item, category="roster", subject_type="team",
        subject_id="nfl_team:kc", claim_type="depth_chart",
    )
    assert second.id == first.id
    assert len(session.scalars(select(SourceClaimRow)).all()) == 1


def test_correction_marker_is_review_cue_and_explicit_target_is_linked(session):
    approve_source(session)
    original = ingest_registered_claim(session, **claim_args())
    correction = parse_one(rss("Correction: lineup report amended", "story-2", "/story/2"))
    assert correction.correction_marker == "correction"
    stored = ingest_feed_item_as_claim(
        session, correction, category="roster", subject_type="team",
        subject_id="nfl_team:kc", claim_type="depth_chart",
        correction_of_claim_id=original.id,
    )
    assert stored.evidence_class == "correction"
    assert stored.correction_of_id == original.id
    relation = session.scalar(select(SourceClaimRelationRow).where(
        SourceClaimRelationRow.claim_id == stored.id
    ))
    assert relation.relation_type == "corrects"


def test_correction_marker_never_guesses_target(session):
    approve_source(session)
    correction = parse_one(rss("Correction: amended report"))
    stored = ingest_feed_item_as_claim(
        session, correction, category="roster", subject_type="team",
        subject_id="nfl_team:kc", claim_type="depth_chart",
    )
    assert stored.evidence_class == "reported_fact"
    assert stored.correction_of_id is None
    assert stored.metadata_json["correction_marker"] == "correction"


def test_correction_target_requires_marker(session):
    approve_source(session)
    original = ingest_registered_claim(session, **claim_args())
    with pytest.raises(SourceIntakeRejected) as error:
        ingest_feed_item_as_claim(
            session, parse_one(), category="roster", subject_type="team",
            subject_id="nfl_team:kc", claim_type="depth_chart",
            correction_of_claim_id=original.id,
        )
    assert error.value.code == "correction_marker_missing"


def test_feed_parser_rejects_future_publication_time():
    xml = rss().replace("11:00:00 GMT", "13:00:00 GMT")
    batch = parse_feed_xml(
        xml, source_key="approved-outlet", publisher_name="Approved Outlet",
        feed_url="https://example.com/rss.xml",
        captured_at=datetime(2026, 12, 18, 12, tzinfo=UTC),
    )
    assert batch.items == ()
    assert batch.skipped == ("entry_0:publication_time_after_capture",)


def test_poll_registered_source_feeds_returns_review_candidates_without_claiming(session, monkeypatch):
    approve_source(session)
    source = session.scalar(select(SourceRegistryRow).where(
        SourceRegistryRow.provider_key == "approved-outlet"
    ))
    source.feed_urls = ["https://example.com/rss.xml"]
    item = parse_one()
    monkeypatch.setattr(
        "app.services.source_intake.fetch_approved_feed",
        lambda *args, **kwargs: type("Batch", (), {"items": (item, item), "skipped": ()})(),
    )
    result = poll_registered_source_feeds(session, source_key="approved-outlet")
    assert result["feeds_checked"] == 1
    assert result["duplicate_items_removed"] == 1
    assert len(result["review_candidates"]) == 1
    assert result["review_candidates"][0]["review_required"] is True
    assert result["claim_persistence"] == "not_performed_requires_human_classification"
    assert session.scalar(select(SourceClaimRow)) is None


def test_poll_registered_source_feeds_reports_partial_failure(session, monkeypatch):
    approve_source(session)
    source = session.scalar(select(SourceRegistryRow).where(
        SourceRegistryRow.provider_key == "approved-outlet"
    ))
    source.feed_urls = ["https://example.com/one.xml", "https://example.com/two.xml"]
    calls = iter([FeedFetchRejected("unavailable"), FeedParseRejected("invalid xml")])
    monkeypatch.setattr(
        "app.services.source_intake.fetch_approved_feed",
        lambda *args, **kwargs: (_ for _ in ()).throw(next(calls)),
    )
    result = poll_registered_source_feeds(session, source_key="approved-outlet")
    assert result["status"] == "completed_with_errors"
    assert result["feeds_failed"] == 2
    assert result["review_candidates"] == []
