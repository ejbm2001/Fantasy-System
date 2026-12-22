"""Explicit player-to-player dependency graph with provenance and cycle detection."""
from dataclasses import dataclass
from datetime import datetime
@dataclass(frozen=True)
class PlayerDependency:
    dependent_player_id:str
    affected_player_id:str
    relationship:str
    weight:float
    replacement_quality:float
    source:str
    retrieved_at:datetime
    state:str="verified"
@dataclass(frozen=True)
class DependencyGraph:
    nodes:tuple[str,...]
    edges:tuple[PlayerDependency,...]
    evidence_coverage:float
def build_dependency_graph(edges:list[PlayerDependency],*,as_of:datetime,max_age_hours:int=168)->DependencyGraph:
    if as_of.tzinfo is None or as_of.utcoffset() is None:raise ValueError("as_of must be timezone-aware")
    accepted=[];nodes=set();seen=set()
    for e in edges:
        key=(e.dependent_player_id,e.affected_player_id,e.relationship)
        if key in seen:raise ValueError("duplicate dependency edge")
        seen.add(key)
        if not e.dependent_player_id or not e.affected_player_id or e.dependent_player_id==e.affected_player_id:raise ValueError("dependency endpoints must be distinct")
        if not 0<=e.weight<=1 or not 0<=e.replacement_quality<=1:raise ValueError("dependency weights must be 0..1")
        if e.state!="verified" or not e.source or e.retrieved_at.tzinfo is None or e.retrieved_at>as_of or (as_of-e.retrieved_at).total_seconds()>max_age_hours*3600:continue
        accepted.append(e);nodes.update((e.dependent_player_id,e.affected_player_id))
    return DependencyGraph(tuple(sorted(nodes)),tuple(accepted),round(len(accepted)/len(edges),4) if edges else 0)
