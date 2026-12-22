"""League-specific scoring from verified stat lines; never assumes standard PPR."""
from dataclasses import dataclass
from datetime import datetime
import hashlib,json,math
@dataclass(frozen=True)
class ThresholdBonus:
    stat:str
    minimum:float
    points:float
    per_occurrence:bool=False
@dataclass(frozen=True)
class PointsAllowedTier:
    minimum:int
    maximum:int|None
    points:float
@dataclass(frozen=True)
class CustomScoringConfig:
    stat_points:dict[str,float]
    required_stats:tuple[str,...]
    threshold_bonuses:tuple[ThresholdBonus,...]=()
    points_allowed_tiers:tuple[PointsAllowedTier,...]=()
    def digest(self)->str:
        payload={"stat_points":self.stat_points,"required_stats":self.required_stats,
            "threshold_bonuses":[{"stat":x.stat,"minimum":x.minimum,"points":x.points,"per_occurrence":x.per_occurrence} for x in self.threshold_bonuses],
            "points_allowed_tiers":[{"minimum":x.minimum,"maximum":x.maximum,"points":x.points} for x in self.points_allowed_tiers]}
        return hashlib.sha256(json.dumps(payload,sort_keys=True,separators=(",",":")).encode()).hexdigest()
@dataclass(frozen=True)
class ScoredStatLine:
    total_points:float
    breakdown:dict[str,float]
    scoring_config_hash:str
    evidence_source:str|None=None
    retrieved_at:datetime|None=None
    decision_eligible:bool=False

def calculate_custom_points(stats:dict[str,float],config:CustomScoringConfig)->ScoredStatLine:
    if not isinstance(stats,dict):raise ValueError("stat line must be a mapping")
    missing=[key for key in config.required_stats if key not in stats]
    if missing:raise ValueError("required scoring stats are missing: "+", ".join(missing))
    if any(not isinstance(v,(int,float)) or isinstance(v,bool) or not math.isfinite(float(v)) for v in stats.values()):
        raise ValueError("stat values must be finite numbers")
    breakdown={}
    for stat,weight in config.stat_points.items():
        if not math.isfinite(weight):raise ValueError("scoring weights must be finite")
        breakdown[stat]=round(float(stats.get(stat,0))*weight,4)
    for bonus in config.threshold_bonuses:
        if bonus.stat not in stats:raise ValueError(f"bonus stat is missing: {bonus.stat}")
        count=float(stats[bonus.stat])
        awarded=(count*bonus.points if bonus.per_occurrence else bonus.points) if count>=bonus.minimum else 0.0
        breakdown[f"bonus:{bonus.stat}:{bonus.minimum:g}"]=round(awarded,4)
    if config.points_allowed_tiers:
        if "points_allowed" in stats:
            points_allowed=int(stats["points_allowed"])
            tier=next((x for x in config.points_allowed_tiers if points_allowed>=x.minimum and (x.maximum is None or points_allowed<=x.maximum)),None)
            if tier is None:raise ValueError("points allowed does not match a configured scoring tier")
            breakdown["points_allowed"]=float(tier.points)
        elif any(float(stats.get(k,0))!=0 for k in ("sacks","defense_interceptions","fumbles_recovered","blocked_kicks","safeties","defense_tds","return_tds")):
            raise ValueError("points_allowed is required for a defensive stat line")
    return ScoredStatLine(round(sum(breakdown.values()),4),breakdown,config.digest())

def score_verified_projected_stats(*,player_id:str,stats:dict[str,float],config:CustomScoringConfig,
        expected_config_hash:str,source:str,retrieved_at:datetime,state:str,as_of:datetime,
        max_age_hours:int=24)->ScoredStatLine:
    if not player_id.strip() or not source.strip():raise ValueError("player and source identity are required")
    if state!="verified" or retrieved_at.tzinfo is None or retrieved_at.utcoffset() is None or as_of.tzinfo is None or as_of.utcoffset() is None:
        raise ValueError("projection evidence must be verified and timezone-aware")
    if retrieved_at>as_of or (as_of-retrieved_at).total_seconds()>max_age_hours*3600:raise ValueError("projection evidence is stale or future-dated")
    if config.digest()!=expected_config_hash:raise ValueError("custom scoring configuration hash mismatch")
    result=calculate_custom_points(stats,config)
    return ScoredStatLine(result.total_points,result.breakdown,result.scoring_config_hash,source,retrieved_at,False)
