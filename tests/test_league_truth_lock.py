from datetime import UTC, datetime, timedelta

import pytest

from app.services.league_truth_lock import (
    REQUIRED_FIELDS,
    LeagueTruthRequest,
    TruthEvidence,
    TruthGateStatus,
    evaluate_league_truth,
)

NOW = datetime(2026, 12, 22, 13, tzinfo=UTC)
LEAGUE = "470.l.131831"
TEAM = "8"
SEASON = 2026


def request(**kwargs):
    values = dict(league_id=LEAGUE, team_id=TEAM, season=SEASON, as_of=NOW)
    values.update(kwargs)
    return LeagueTruthRequest(**values)


def complete_evidence(**overrides):
    items = []
    for field in REQUIRED_FIELDS:
        values = dict(
            field=field,
            value={"verified": field},
            state="verified",
            source="fixture:trusted-provider",
            retrieved_at=NOW - timedelta(minutes=5),
            league_id=LEAGUE,
            team_id=TEAM,
            season=SEASON,
        )
        values.update(overrides.get(field, {}))
        items.append(TruthEvidence(**values))
    return items


def test_all_fresh_verified_scoped_evidence_allows_gate():
    result = evaluate_league_truth(request(), complete_evidence())
    assert result.status is TruthGateStatus.ALLOW
    assert result.may_make_consequential_decision
    assert set(result.verified_fields) == set(REQUIRED_FIELDS)
    assert len(result.provenance) == len(REQUIRED_FIELDS)


def test_missing_required_context_blocks_gate():
    evidence = complete_evidence()[:-1]
    result = evaluate_league_truth(request(), evidence)
    assert result.status is TruthGateStatus.BLOCK
    assert "availability" in result.missing_fields


@pytest.mark.parametrize("field", REQUIRED_FIELDS)
def test_each_required_field_must_be_verified(field):
    evidence = complete_evidence(**{field: {"state": "inferred"}})
    result = evaluate_league_truth(request(), evidence)
    assert result.status is TruthGateStatus.BLOCK
    assert any(field in reason for reason in result.blocked_reasons)


@pytest.mark.parametrize("field", ("roster", "opponent", "availability"))
def test_freshness_limits_are_enforced(field):
    evidence = complete_evidence(**{
        field: {"retrieved_at": NOW - timedelta(hours=1)}
    })
    result = evaluate_league_truth(request(), evidence)
    assert result.status is TruthGateStatus.BLOCK
    assert any(field in reason and "stale" in reason for reason in result.blocked_reasons)


def test_wrong_league_or_team_scope_blocks_even_if_otherwise_fresh():
    evidence = complete_evidence(roster={"team_id": "2"})
    result = evaluate_league_truth(request(), evidence)
    assert result.status is TruthGateStatus.BLOCK
    assert any("scope mismatch" in reason for reason in result.blocked_reasons)


def test_duplicate_claims_block_for_conflict_review():
    evidence = complete_evidence()
    evidence.append(evidence[0])
    result = evaluate_league_truth(request(), evidence)
    assert result.status is TruthGateStatus.BLOCK
    assert any("duplicate claims" in reason for reason in result.blocked_reasons)


def test_future_dated_evidence_blocks():
    evidence = complete_evidence(availability={"retrieved_at": NOW + timedelta(seconds=1)})
    result = evaluate_league_truth(request(), evidence)
    assert result.status is TruthGateStatus.BLOCK
    assert any("future" in reason for reason in result.blocked_reasons)


def test_missing_source_or_empty_payload_blocks():
    evidence = complete_evidence(scoring_settings={"source": ""})
    result = evaluate_league_truth(request(), evidence)
    assert result.status is TruthGateStatus.BLOCK
    assert any("source is missing" in reason for reason in result.blocked_reasons)

    evidence = complete_evidence(roster={"value": {}})
    result = evaluate_league_truth(request(), evidence)
    assert result.status is TruthGateStatus.BLOCK
    assert any("no usable value" in reason for reason in result.blocked_reasons)


def test_naive_request_timestamp_is_rejected():
    with pytest.raises(ValueError, match="timezone-aware"):
        evaluate_league_truth(
            request(as_of=datetime(2026, 12, 22, 13)),
            complete_evidence(),
        )
