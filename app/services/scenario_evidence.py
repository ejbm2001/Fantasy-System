"""Fresh provenance-bearing player context loader for scenario analysis."""
import json
from datetime import UTC, datetime, timedelta
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.db.models import EvidenceRow
from app.services.integrity_firewall import EvidenceState

class CandidateEvidence(BaseModel):
    model_config=ConfigDict(extra="forbid",frozen=True)
    player_id: str
    usage: dict
    opponent: dict
    defense: dict
    sources: dict[str,str]
    retrieved_at: datetime

def load_candidate_evidence_for_player(session: Session, *, player_id: str,
                                       now: datetime | None=None,
                                       max_age: timedelta=timedelta(hours=24)) -> CandidateEvidence:
    now=now or datetime.now(UTC)
    if now.tzinfo is None or now.utcoffset() is None: raise ValueError("now must be timezone-aware")
    categories=("usage","opponent","defense")
    selected={}
    for category in categories:
        row=session.scalar(select(EvidenceRow).where(
            EvidenceRow.entity_id==player_id,EvidenceRow.category==category,
            EvidenceRow.state==EvidenceState.VERIFIED.value
        ).order_by(EvidenceRow.retrieved_at.desc()))
        if row is None: raise ValueError(f"{category} evidence is missing")
        retrieved=row.retrieved_at
        if retrieved.tzinfo is None: retrieved=retrieved.replace(tzinfo=UTC)
        if retrieved>now or now-retrieved>max_age: raise ValueError(f"{category} evidence is stale")
        try: value=json.loads(row.value)
        except (ValueError,TypeError): value={"value":row.value}
        if not isinstance(value,dict): value={"value":value}
        selected[category]=(value,row,retrieved)
    latest=max(x[2] for x in selected.values())
    return CandidateEvidence(player_id=player_id,usage=selected["usage"][0],
        opponent=selected["opponent"][0],defense=selected["defense"][0],
        sources={k:v[1].provider for k,v in selected.items()},retrieved_at=latest)
