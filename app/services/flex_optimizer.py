"""Legal lineup assignment with maximum projected points and FLEX preservation."""
from dataclasses import dataclass
from datetime import datetime
from math import isfinite
@dataclass(frozen=True)
class LineupPlayer:
    player_id:str
    eligible_positions:tuple[str,...]
    projected_points:float
    source:str
    retrieved_at:datetime
    state:str="verified"
@dataclass(frozen=True)
class LineupSlot:
    slot_id:str
    accepted_positions:tuple[str,...]
@dataclass(frozen=True)
class LineupOptimization:
    assignments:dict[str,str]
    bench:tuple[str,...]
    projected_points:float
    flex_preservation_score:int
    decision_eligible:bool=False
def optimize_lineup(players:list[LineupPlayer],slots:list[LineupSlot],*,as_of:datetime,max_age_hours:int=24)->LineupOptimization:
    if as_of.tzinfo is None or as_of.utcoffset() is None:raise ValueError("as_of must be timezone-aware")
    if not slots or len(slots)>20:raise ValueError("lineup must contain 1..20 slots")
    if len({p.player_id for p in players})!=len(players) or len({s.slot_id for s in slots})!=len(slots):raise ValueError("player and slot IDs must be unique")
    valid=[]
    for p in players:
        if p.state!="verified" or not p.source or p.retrieved_at.tzinfo is None or p.retrieved_at>as_of or (as_of-p.retrieved_at).total_seconds()>max_age_hours*3600:continue
        if not isfinite(p.projected_points) or not p.eligible_positions:raise ValueError("verified player projections and eligibility are required")
        valid.append(p)
    if len(valid)<len(slots):raise ValueError("not enough verified eligible players to fill lineup")
    # Constrained slots first; this avoids consuming scarce position eligibility.
    ordered=sorted(slots,key=lambda s:(sum(any(pos in p.eligible_positions for pos in s.accepted_positions) for p in valid),len(s.accepted_positions),s.slot_id))
    best=None
    def search(i,used,assign,total,flex_score):
        nonlocal best
        if i==len(ordered):
            key=(round(total,8),flex_score)
            if best is None or key>best[0]:best=(key,dict(assign),total,flex_score)
            return
        slot=ordered[i]
        choices=[p for p in valid if p.player_id not in used and set(p.eligible_positions)&set(slot.accepted_positions)]
        choices.sort(key=lambda p:(-p.projected_points,p.player_id))
        for p in choices:
            assign[slot.slot_id]=p.player_id
            # Prefer flexible players in multi-position FLEX slots on equal-point solutions.
            bonus=1 if len(slot.accepted_positions)>1 and len(set(p.eligible_positions)&set(slot.accepted_positions))>1 else 0
            search(i+1,used|{p.player_id},assign,total+p.projected_points,flex_score+bonus)
            del assign[slot.slot_id]
    search(0,set(),{},0.0,0)
    if best is None:raise ValueError("no legal complete lineup assignment exists")
    assigned=set(best[1].values())
    return LineupOptimization(best[1],tuple(sorted(p.player_id for p in valid if p.player_id not in assigned)),round(best[2],3),best[3])
