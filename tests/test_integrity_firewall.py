from datetime import UTC, datetime, timedelta

import pytest
from pydantic import ValidationError

from app.services.integrity_firewall import (
    ConflictLedger,
    EvidenceCategory,
    EvidenceRecord,
    EvidenceState,
    PlayerIdentityCrosswalk,
    evidence_is_current,
    hash_payload,
)

NOW = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)


def record(**overrides):
    data = {
        "entity_type": "player",
        "entity_id": "nfl:player:123",
        "category": EvidenceCategory.TEAM_ASSIGNMENT,
        "value": "KC",
        "provider": "provider-a",
        "provider_record_id": "123",
        "state": EvidenceState.VERIFIED,
        "retrieved_at": NOW,
    }
    data.update(overrides)
    return EvidenceRecord(**data)


def test_evidence_requires_timezone_and_rejects_extra_fields():
    with pytest.raises(ValidationError):
        record(retrieved_at=datetime(2026, 12, 1, 12))
    with pytest.raises(ValidationError):
        record(untrusted_extra="not allowed")


def test_category_freshness_and_missing_policy_fail_closed():
    assert evidence_is_current(record(), now=NOW)
    assert not evidence_is_current(record(retrieved_at=NOW - timedelta(hours=13)), now=NOW)
    assert not evidence_is_current(record(), now=NOW, policies={})


def test_negative_freshness_policy_is_rejected():
    with pytest.raises(ValueError, match="must not be negative"):
        evidence_is_current(
            record(), now=NOW, policies={EvidenceCategory.TEAM_ASSIGNMENT: -timedelta(seconds=1)}
        )


def test_crosswalk_resolves_provider_ids_not_names():
    crosswalk = PlayerIdentityCrosswalk()
    crosswalk.add("Yahoo", "p-1", "nfl:123")
    assert crosswalk.resolve("yahoo", "p-1") == "nfl:123"
    assert crosswalk.resolve("yahoo", "same-display-name") is None


def test_crosswalk_rejects_identity_collision():
    crosswalk = PlayerIdentityCrosswalk()
    crosswalk.add("espn", "42", "nfl:player:1")
    with pytest.raises(ValueError, match="identity collision"):
        crosswalk.add("espn", "42", "nfl:player:2")


def test_conflict_ledger_records_but_never_resolves_conflicts():
    ledger = ConflictLedger()
    assert ledger.add(record()) is None
    conflict = ledger.add(record(value="DEN", provider="provider-b"))
    assert conflict is not None
    assert conflict.values == ["DEN", "KC"]
    assert conflict.providers == ["provider-a", "provider-b"]
    assert len(ledger.conflicts) == 1


def test_unverified_claim_does_not_create_conflict():
    ledger = ConflictLedger()
    ledger.add(record())
    assert ledger.add(record(value="DEN", state=EvidenceState.INFERRED)) is None


def test_payload_hash_is_stable_sha256():
    assert hash_payload(b"dna") == (
        "d0331ca087d6901424950a896dcc66d77de4758143396fa594bbdf343e09a843"
    )


def test_future_dated_evidence_is_not_current():
    assert not evidence_is_current(
        record(retrieved_at=NOW + timedelta(seconds=1)),
        now=NOW,
    )


@pytest.mark.parametrize(
    "field",
    ["entity_type", "entity_id", "value", "provider", "provider_record_id"],
)
def test_whitespace_only_evidence_identity_fields_are_rejected(field):
    with pytest.raises(ValidationError):
        record(**{field: "   "})


def test_conflict_ledger_does_not_mix_entities_or_categories():
    ledger = ConflictLedger()
    ledger.add(record())
    assert ledger.add(record(value="DEN", entity_id="nfl:player:456")) is None
    assert ledger.add(record(value="DEN", category=EvidenceCategory.INJURY)) is None
    assert ledger.conflicts == ()
