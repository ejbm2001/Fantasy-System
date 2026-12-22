from datetime import UTC,datetime
from app.schemas.start_sit import RecommendationExplanation,ExplanationEvidence
from app.services.recommendation_explanation import build_recommendation_explanation

def test_explanation_requires_fresh_verified_categories():
    now=datetime(2026,12,22,12,tzinfo=UTC)
    categories=["projection","availability","usage","opponent","defense"]
    obj=RecommendationExplanation(recommendation_type="start_sit",summary="A better projection with evidence.",evidence=[ExplanationEvidence(category=x,statement="Verified evidence",source="feed",retrieved_at=now,state="verified") for x in categories])
    assert build_recommendation_explanation(obj)["decision_status"]=="ready_for_human_review"
    incomplete=RecommendationExplanation(recommendation_type="start_sit",summary="Incomplete",evidence=[ExplanationEvidence(category="projection",statement="Only projection",source="feed",retrieved_at=now,state="verified")])
    assert build_recommendation_explanation(incomplete)["decision_status"]=="blocked"
