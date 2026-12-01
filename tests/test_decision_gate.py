from datetime import UTC, datetime, timedelta

from app.services.decision_gate import GateStatus, evaluate_decision_safety
from app.services.integrity_firewall import EvidenceCategory, EvidenceRecord, EvidenceState


NOW = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)


def evidence(category, value="KC", *, state=EvidenceState.VERIFIED, age=timedelta()):
    return EvidenceRecord(
        entity_type="player",
        entity_id="nfl:player:123",
        category=category,
        value=value,
        provider="trusted-feed",
        provider_record_id="123",
        state=state,
        retrieved_at=NOW - age,
    )


def test_gate_allows_current_verified_nonconflicting_evidence():
    result = evaluate_decision_safety(
        [evidence(EvidenceCategory.TEAM_ASSIGNMENT)],
        required_categories={EvidenceCategory.TEAM_ASSIGNMENT},
        now=NOW,
    )
    assert result.status == GateStatus.ALLOW
    assert result.reasons == []


def test_gate_blocks_missing_unverified_and_stale_evidence():
    result = evaluate_decision_safety(
        [evidence(EvidenceCategory.INJURY, state=EvidenceState.INFERRED)],
        required_categories={EvidenceCategory.INJURY, EvidenceCategory.TEAM_ASSIGNMENT},
        now=NOW,
    )
    assert result.status == GateStatus.BLOCK
    assert len(result.reasons) == 2


def test_gate_blocks_conflicting_verified_claims():
    result = evaluate_decision_safety(
        [
            evidence(EvidenceCategory.TEAM_ASSIGNMENT, "KC"),
            evidence(EvidenceCategory.TEAM_ASSIGNMENT, "DEN"),
        ],
        required_categories={EvidenceCategory.TEAM_ASSIGNMENT},
        now=NOW,
    )
    assert result.status == GateStatus.BLOCK
    assert "conflicting" in result.reasons[0]


def test_gate_blocks_stale_evidence():
    result = evaluate_decision_safety(
        [evidence(EvidenceCategory.INJURY, age=timedelta(hours=5))],
        required_categories={EvidenceCategory.INJURY},
        now=NOW,
    )
    assert result.status == GateStatus.BLOCK
