"""Evidence coverage checks for human-reviewable recommendation explanations."""
from datetime import UTC, datetime
from pydantic import BaseModel
from app.schemas.start_sit import RecommendationExplanation

_REQUIRED={
 "start_sit":{"projection","availability","usage","opponent","defense"},
 "waiver":{"projection","availability","usage","opponent"},
}
def build_recommendation_explanation(explanation: RecommendationExplanation | BaseModel) -> dict:
    kind=explanation.recommendation_type
    required=_REQUIRED.get(kind)
    if required is None: raise ValueError("unsupported recommendation type")
    now=datetime.now(UTC); found=set(); stale=set(); invalid=set()
    for item in explanation.evidence:
        category=item.category.lower()
        if item.state!="verified": invalid.add(category); continue
        retrieved=item.retrieved_at
        if retrieved.tzinfo is None or retrieved.utcoffset() is None or retrieved>now or (now-retrieved).total_seconds()>86400:
            stale.add(category); continue
        if item.source.strip() and item.statement.strip(): found.add(category)
    missing=sorted(required-found)
    stale_required=sorted(required & stale)
    invalid_required=sorted(required & invalid)
    ready=not missing and not stale_required and not invalid_required
    return {"recommendation_type":kind,"decision_status":"ready_for_human_review" if ready else "blocked",
            "summary":explanation.summary,"coverage":{"required_categories":sorted(required),
            "verified_categories":sorted(found),"missing_categories":missing,
            "stale_categories":stale_required,"nonverified_categories":invalid_required},
            "risks":list(explanation.risks),"alternatives":list(explanation.alternatives),
            "warning":"Human review required; explanation completeness does not replace server-side evidence gates."}
