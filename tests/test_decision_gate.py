from datetime import UTC, datetime, timedelta

import pytest

from app.services.decision_gate import GateStatus, evaluate_decision_safety
from app.services.integrity_firewall import EvidenceCategory, EvidenceRecord, EvidenceState

NOW = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
TARGET = {"entity_type": "player", "entity_id": "nfl:player:123"}


def evidence(category, value="KC", *, state=EvidenceState.VERIFIED, age=timedelta(), **entity):
    return EvidenceRecord(
        entity_type=entity.get("entity_type", TARGET["entity_type"]),
        entity_id=entity.get("entity_id", TARGET["entity_id"]),
        category=category,
        value=value,
        provider="trusted-feed",
        provider_record_id="123",
        state=state,
        retrieved_at=NOW - age,
    )


def evaluate(records, categories):
    return evaluate_decision_safety(
        records,
        **TARGET,
        required_categories=categories,
        now=NOW,
    )


def test_gate_allows_current_verified_nonconflicting_evidence():
    result = evaluate(
        [evidence(EvidenceCategory.TEAM_ASSIGNMENT)],
        {EvidenceCategory.TEAM_ASSIGNMENT},
    )
    assert result.status == GateStatus.ALLOW
    assert result.reasons == []
    assert result.entity_id == TARGET["entity_id"]


def test_gate_blocks_missing_unverified_and_stale_evidence():
    result = evaluate(
        [evidence(EvidenceCategory.INJURY, state=EvidenceState.INFERRED)],
        {EvidenceCategory.INJURY, EvidenceCategory.TEAM_ASSIGNMENT},
    )
    assert result.status == GateStatus.BLOCK
    assert len(result.reasons) == 2


def test_gate_blocks_conflicting_verified_claims_for_target_entity():
    result = evaluate(
        [
            evidence(EvidenceCategory.TEAM_ASSIGNMENT, "KC"),
            evidence(EvidenceCategory.TEAM_ASSIGNMENT, "DEN"),
        ],
        {EvidenceCategory.TEAM_ASSIGNMENT},
    )
    assert result.status == GateStatus.BLOCK
    assert "conflicting" in result.reasons[0]


def test_other_players_evidence_cannot_satisfy_target_requirement():
    result = evaluate(
        [
            evidence(
                EvidenceCategory.TEAM_ASSIGNMENT,
                "KC",
                entity_id="nfl:player:other",
            )
        ],
        {EvidenceCategory.TEAM_ASSIGNMENT},
    )
    assert result.status == GateStatus.BLOCK
    assert "missing" in result.reasons[0]


def test_other_players_conflicting_evidence_does_not_block_target():
    result = evaluate(
        [
            evidence(EvidenceCategory.TEAM_ASSIGNMENT, "KC"),
            evidence(
                EvidenceCategory.TEAM_ASSIGNMENT,
                "DEN",
                entity_id="nfl:player:other",
            ),
        ],
        {EvidenceCategory.TEAM_ASSIGNMENT},
    )
    assert result.status == GateStatus.ALLOW


def test_gate_blocks_stale_evidence():
    result = evaluate(
        [evidence(EvidenceCategory.INJURY, age=timedelta(hours=5))],
        {EvidenceCategory.INJURY},
    )
    assert result.status == GateStatus.BLOCK


@pytest.mark.parametrize(
    ("entity_type", "entity_id"),
    [("", "player:1"), ("player", " "), (" ", " ")],
)
def test_gate_rejects_blank_target_identity(entity_type, entity_id):
    with pytest.raises(ValueError, match="must not be blank"):
        evaluate_decision_safety(
            [],
            entity_type=entity_type,
            entity_id=entity_id,
            required_categories={EvidenceCategory.TEAM_ASSIGNMENT},
            now=NOW,
        )


def test_gate_rejects_naive_evaluation_time():
    with pytest.raises(ValueError, match="timezone"):
        evaluate_decision_safety(
            [],
            **TARGET,
            required_categories={EvidenceCategory.TEAM_ASSIGNMENT},
            now=datetime(2026, 12, 1, 12, 0),
        )


def test_gate_blocks_when_no_required_categories_are_configured():
    result = evaluate_decision_safety(
        [],
        **TARGET,
        required_categories=set(),
        now=NOW,
    )
    assert result.status == GateStatus.BLOCK
    assert result.reasons == ["no required evidence categories configured"]


def test_gate_blocks_future_dated_verified_evidence():
    result = evaluate_decision_safety(
        [
            evidence(
                EvidenceCategory.TEAM_ASSIGNMENT,
                age=-timedelta(minutes=1),
            )
        ],
        **TARGET,
        required_categories={EvidenceCategory.TEAM_ASSIGNMENT},
        now=NOW,
    )
    assert result.status == GateStatus.BLOCK
    assert "missing, unverified or stale" in result.reasons[0]


def test_gate_blocks_when_required_evidence_is_not_verified():
    result = evaluate(
        [evidence(EvidenceCategory.TEAM_ASSIGNMENT, state=EvidenceState.UNKNOWN)],
        {EvidenceCategory.TEAM_ASSIGNMENT},
    )
    assert result.status == GateStatus.BLOCK
