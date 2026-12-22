"""Source reliability tracking from verified, resolved forecast outcomes."""
from dataclasses import dataclass
@dataclass(frozen=True)
class SourceForecast:
    source_id:str
    predicted_value:float
    actual_value:float
    state:str
    source_record_id:str
@dataclass(frozen=True)
class SourceReliabilityReport:
    source_id:str
    sample_size:int
    mean_absolute_error:float|None
    mean_signed_error:float|None
    reliability_band:str
def evaluate_source_reliability(forecasts:list[SourceForecast],*,minimum_sample:int=30)->SourceReliabilityReport:
    if not forecasts:raise ValueError("source forecasts are required")
    ids={x.source_id for x in forecasts}
    if len(ids)!=1:raise ValueError("evaluate one source at a time")
    valid=[x for x in forecasts if x.state=="verified" and x.source_record_id]
    errors=[x.predicted_value-x.actual_value for x in valid]
    mae=sum(abs(x) for x in errors)/len(errors) if errors else None
    bias=sum(errors)/len(errors) if errors else None
    band="insufficient_sample" if len(valid)<minimum_sample else "high" if mae is not None and mae<=5 else "moderate" if mae is not None and mae<=10 else "low"
    return SourceReliabilityReport(next(iter(ids)),len(valid),round(mae,4) if mae is not None else None,round(bias,4) if bias is not None else None,band)
