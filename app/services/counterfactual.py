"""Paired scenario counterfactuals for lineup, waiver, trade, and roster choices."""
from dataclasses import dataclass
from math import isfinite
@dataclass(frozen=True)
class CounterfactualOutcome:
    scenario_id:str
    weight:float
    baseline_value:float
    alternative_value:float
    state:str
    source:str
@dataclass(frozen=True)
class CounterfactualResult:
    expected_delta:float
    downside_probability:float
    worst_case_delta:float
    scenario_count:int
    decision_eligible:bool=False
def compare_counterfactuals(outcomes:list[CounterfactualOutcome])->CounterfactualResult:
    if not outcomes:raise ValueError("counterfactual scenarios are required")
    if any(o.state!="verified" or not o.source.strip() for o in outcomes):raise ValueError("all scenarios must have verified provenance")
    if len({o.scenario_id for o in outcomes})!=len(outcomes):raise ValueError("scenario IDs must be unique")
    if any(not isfinite(o.weight) or o.weight<=0 or not isfinite(o.baseline_value) or not isfinite(o.alternative_value) for o in outcomes):raise ValueError("scenario values and weights must be finite and positive")
    total=sum(o.weight for o in outcomes);deltas=[(o.alternative_value-o.baseline_value,o.weight) for o in outcomes]
    expected=sum(d*w for d,w in deltas)/total
    downside=sum(w for d,w in deltas if d<0)/total
    return CounterfactualResult(round(expected,5),round(downside,5),round(min(d for d,_ in deltas),5),len(outcomes))
