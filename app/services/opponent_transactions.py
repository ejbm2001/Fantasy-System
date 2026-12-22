"""Detect meaningful rival roster transactions from authenticated league snapshots."""
from dataclasses import dataclass
from datetime import datetime
@dataclass(frozen=True)
class RosterTransaction:
    team_id:str
    player_id:str
    action:str
    position:str
    source:str
    retrieved_at:datetime
    state:str="verified"
@dataclass(frozen=True)
class RivalTransactionImpact:
    team_id:str
    player_id:str
    action:str
    impact:str
def detect_rival_transactions(previous:list[RosterTransaction],current:list[RosterTransaction],*,as_of:datetime)->tuple[RivalTransactionImpact,...]:
    if as_of.tzinfo is None:raise ValueError("as_of must be timezone-aware")
    def index(rows):
        out={}
        for x in rows:
            if x.state!="verified" or not x.source or x.retrieved_at.tzinfo is None or x.retrieved_at>as_of:continue
            out[(x.team_id,x.player_id)]=x
        return out
    old,new=index(previous),index(current);result=[]
    for key,item in new.items():
        prior=old.get(key)
        if prior is None or prior.action!=item.action:
            if item.action.lower() in {"add","drop","trade","ir","activate"}:
                result.append(RivalTransactionImpact(item.team_id,item.player_id,item.action,"Rival roster state changed; reassess waiver competition and opponent lineup context."))
    return tuple(result)
