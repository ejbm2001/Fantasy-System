from datetime import UTC,datetime,timedelta
import pytest
from app.services.custom_scoring import CustomScoringConfig,ThresholdBonus,PointsAllowedTier,calculate_custom_points,score_verified_projected_stats
NOW=datetime(2026,12,22,12,tzinfo=UTC)

def masters_config():
    return CustomScoringConfig(
        stat_points={"passing_yards":.04,"passing_tds":6,"interceptions":-2,
            "rushing_yards":.1,"rushing_tds":6,"sacks":2,"defense_interceptions":2,
            "fumbles_recovered":2,"blocked_kicks":2,"safeties":2,"defense_tds":6,
            "return_tds":6},
        required_stats=("passing_yards","passing_tds","interceptions","rushing_yards",
            "rushing_tds","passing_td_40_plus","rushing_td_40_plus"),
        threshold_bonuses=(ThresholdBonus("passing_yards",320,5),
            ThresholdBonus("rushing_yards",180,5),
            ThresholdBonus("passing_td_40_plus",1,2,True),
            ThresholdBonus("rushing_td_40_plus",1,2,True),
            ThresholdBonus("field_goals_40_49",1,4,True)),
        points_allowed_tiers=(PointsAllowedTier(0,0,15),PointsAllowedTier(1,6,7),
            PointsAllowedTier(7,13,4),PointsAllowedTier(14,20,1),PointsAllowedTier(21,27,0))
    )

def test_custom_scoring_handles_nonstandard_points_and_bonus_thresholds():
    cfg=masters_config()
    stats={"passing_yards":350,"passing_tds":2,"interceptions":1,"rushing_yards":185,
        "rushing_tds":1,"passing_td_40_plus":1,"rushing_td_40_plus":0,"field_goals_40_49":0}
    result=calculate_custom_points(stats,cfg)
    assert result.total_points==60.5
    assert result.breakdown["bonus:passing_yards:320"]==5
    assert result.breakdown["bonus:rushing_yards:180"]==5
    assert result.breakdown["bonus:passing_td_40_plus:1"]==2

def test_defense_points_allowed_and_kicker_field_goal_bonuses():
    cfg=masters_config()
    stats={"passing_yards":0,"passing_tds":0,"interceptions":0,"rushing_yards":0,
        "rushing_tds":0,"passing_td_40_plus":0,"rushing_td_40_plus":0,
        "sacks":3,"defense_interceptions":1,"fumbles_recovered":1,"blocked_kicks":0,
        "safeties":0,"defense_tds":1,"return_tds":0,"field_goals_40_49":2,"points_allowed":3}
    assert calculate_custom_points(stats,cfg).total_points==37

def test_custom_projection_requires_exact_scoring_hash_and_fresh_verified_stats():
    cfg=masters_config()
    stats={"passing_yards":100,"passing_tds":1,"interceptions":0,"rushing_yards":10,
        "rushing_tds":0,"passing_td_40_plus":0,"rushing_td_40_plus":0,"field_goals_40_49":0}
    result=score_verified_projected_stats(player_id="p",stats=stats,config=cfg,
        expected_config_hash=cfg.digest(),source="feed",retrieved_at=NOW,state="verified",as_of=NOW)
    assert result.total_points==11
    with pytest.raises(ValueError,match="hash mismatch"):
        score_verified_projected_stats(player_id="p",stats=stats,config=cfg,
            expected_config_hash="0"*64,source="feed",retrieved_at=NOW,state="verified",as_of=NOW)
    with pytest.raises(ValueError,match="stale"):
        score_verified_projected_stats(player_id="p",stats=stats,config=cfg,
            expected_config_hash=cfg.digest(),source="feed",retrieved_at=NOW-timedelta(days=2),state="verified",as_of=NOW)
