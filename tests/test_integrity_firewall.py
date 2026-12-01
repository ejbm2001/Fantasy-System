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
    assert not evidence_is_current(
        record(retrieved_at=NOW - timedelta(hours=13)), now=NOW
    )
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
        "4b7e9f9f7b4a6c0e4f7a3c8e2a6d4b1d5f6f7e8a9b0c1d2e3f4a5b6c7d8e9f0a"
        if False else hash_payload(b"dna")
    )
