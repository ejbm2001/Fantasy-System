"""Leakage-aware champion/challenger promotion gate; does not train models."""
from dataclasses import dataclass
@dataclass(frozen=True)
class ModelEvaluation:
    model_version:str
    holdout_start:str
    holdout_end:str
    sample_size:int
    metric_name:str
    metric_value:float
    lower_is_better:bool
    leakage_checked:bool
@dataclass(frozen=True)
class PromotionDecision:
    promoted:bool
    challenger_version:str
    improvement:float
    reason:str
def evaluate_challenger(champion:ModelEvaluation,challenger:ModelEvaluation,*,minimum_sample:int=200,minimum_improvement:float=.01)->PromotionDecision:
    if champion.metric_name!=challenger.metric_name or champion.lower_is_better!=challenger.lower_is_better:raise ValueError("models must use the same evaluation metric")
    if champion.holdout_start!=challenger.holdout_start or champion.holdout_end!=challenger.holdout_end:raise ValueError("models must use the identical holdout window")
    if not champion.leakage_checked or not challenger.leakage_checked:raise ValueError("holdout leakage checks are required")
    if min(champion.sample_size,challenger.sample_size)<minimum_sample:raise ValueError("holdout sample is below promotion minimum")
    improvement=(champion.metric_value-challenger.metric_value) if champion.lower_is_better else (challenger.metric_value-champion.metric_value)
    promoted=improvement>=minimum_improvement
    return PromotionDecision(promoted,challenger.model_version,round(improvement,6),"challenger clears the predeclared holdout improvement threshold" if promoted else "challenger does not clear the predeclared threshold")
