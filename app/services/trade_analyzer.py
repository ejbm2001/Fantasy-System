"""Counterfactual trade package comparison using league-scoped asset evidence."""
from dataclasses import dataclass
from datetime import datetime
from math import isfinite
@dataclass(frozen=True)
class TradeAsset:
    player_id:str
    position:str
    weekly_value:float
    replacement_level:float
    schedule_adjustment:float
    risk_penalty:float
    source:str
    retrieved_at:datetime
    state:str="verified"
@dataclass(frozen=True)
class TradeAssessment:
    incoming_value:float
    outgoing_value:float
    net_value:float
    incoming_roster_fit:float
    recommendation:str
    decision_eligible:bool=False
def analyze_trade(incoming:list[TradeAsset],outgoing:list[TradeAsset],*,league_id:str,configuration_hash:str,as_of:datetime,max_age_hours:int=24)->TradeAssessment:
    if not league_id.strip() or len(configuration_hash)!=64 or as_of.tzinfo is None:raise ValueError("verified league identity and aware timestamp required")
    if not incoming or not outgoing:raise ValueError("trade packages must contain assets on both sides")
    def value(asset):
        if asset.state!="verified" or not asset.source or asset.retrieved_at.tzinfo is None or asset.retrieved_at>as_of or (as_of-asset.retrieved_at).total_seconds()>max_age_hours*3600:raise ValueError("trade asset evidence is stale or unverified")
        if not all(isfinite(x) for x in (asset.weekly_value,asset.replacement_level,asset.schedule_adjustment,asset.risk_penalty)):raise ValueError("trade values must be finite")
        return asset.weekly_value-asset.replacement_level+asset.schedule_adjustment-asset.risk_penalty
    iv=sum(value(a) for a in incoming);ov=sum(value(a) for a in outgoing)
    fit=sum(max(0,value(a)) for a in incoming)
    net=iv-ov
    return TradeAssessment(round(iv,3),round(ov,3),round(net,3),round(fit,3),"incoming package higher on supplied verified inputs" if net>0 else "outgoing package higher on supplied verified inputs" if net<0 else "packages are even on supplied inputs")
