from dna.schemas import SafetyDecision


def recommendation_safety_gate(
    *,
    league_truth_status: str,
    player_availability: str,
    data_is_fresh: bool,
    required_fields_verified: bool,
) -> SafetyDecision:
    reasons: list[str] = []
    if league_truth_status != "verified":
        reasons.append("League configuration is not fully verified.")
    if player_availability != "available":
        reasons.append("Player availability is not confirmed as available.")
    if not data_is_fresh:
        reasons.append("One or more required data sources are stale.")
    if not required_fields_verified:
        reasons.append("One or more critical input fields are unverified.")
    return SafetyDecision(allowed=not reasons, reasons=reasons)
