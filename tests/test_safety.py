from dna.safety import recommendation_safety_gate


def test_safety_gate_allows_only_fully_verified_inputs():
    result = recommendation_safety_gate(
        league_truth_status="verified",
        player_availability="available",
        data_is_fresh=True,
        required_fields_verified=True,
    )
    assert result.allowed is True
    assert result.reasons == []


def test_safety_gate_blocks_unknown_league_truth():
    result = recommendation_safety_gate(
        league_truth_status="unknown",
        player_availability="available",
        data_is_fresh=True,
        required_fields_verified=True,
    )
    assert result.allowed is False
    assert any("League configuration" in reason for reason in result.reasons)


def test_safety_gate_blocks_multiple_risks():
    result = recommendation_safety_gate(
        league_truth_status="conflicted",
        player_availability="questionable",
        data_is_fresh=False,
        required_fields_verified=False,
    )
    assert result.allowed is False
    assert len(result.reasons) == 4


def test_safety_gate_blocks_inferred_truth_and_stale_or_unknown_availability():
    result = recommendation_safety_gate(
        league_truth_status="inferred",
        player_availability="unknown",
        data_is_fresh=False,
        required_fields_verified=False,
    )
    assert result.allowed is False
    assert len(result.reasons) == 4
