"""Persisted evidence integrity audit for source, conflict, and freshness gates."""
from dataclasses import dataclass
from datetime import UTC,datetime,timedelta
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.db.models import ConflictRow,EvidenceRow
INTEGRITY_POLICY_VERSION="dna-evidence-lock-v2"
@dataclass(frozen=True)
class IntegrityAudit:
    entity_id:str
    status:str
    verified_categories:tuple[str,...]
    blocked_categories:tuple[str,...]
    reasons:tuple[str,...]
def verify_persisted_evidence(session:Session,*,entity_id:str,required_categories:list[str],
        as_of:datetime,max_age:timedelta=timedelta(hours=24))->IntegrityAudit:
    if not entity_id.strip() or not required_categories:raise ValueError("entity and required categories are required")
    if as_of.tzinfo is None or as_of.utcoffset() is None or max_age.total_seconds()<=0:raise ValueError("invalid audit time or evidence age")
    rows=session.scalars(select(EvidenceRow).where(EvidenceRow.entity_id==entity_id,
        EvidenceRow.category.in_(required_categories)).order_by(EvidenceRow.retrieved_at.desc())).all()
    verified=[];blocked=[];reasons=[]
    for category in required_categories:
        claims=[r for r in rows if r.category==category]
        if not claims:
            blocked.append(category);reasons.append(f"{category}: missing");continue
        values={r.value for r in claims if r.state=="verified"}
        if len(values)>1:
            blocked.append(category);reasons.append(f"{category}: conflicting persisted values");continue
        row=claims[0]
        stamp=row.retrieved_at.replace(tzinfo=UTC) if row.retrieved_at.tzinfo is None else row.retrieved_at
        conflict=session.scalar(select(ConflictRow.id).where(ConflictRow.entity_id==entity_id,ConflictRow.category==category))
        if conflict is not None:
            blocked.append(category);reasons.append(f"{category}: unresolved conflict record");continue
        if row.state!="verified" or not row.provider or not row.source_url or not row.source_record_id or len(row.payload_sha256)!=64:
            blocked.append(category);reasons.append(f"{category}: state or provenance is incomplete");continue
        if stamp>as_of or as_of-stamp>max_age:
            blocked.append(category);reasons.append(f"{category}: stale or future-dated");continue
        verified.append(category)
    return IntegrityAudit(entity_id,"allow" if not blocked else "block",tuple(verified),tuple(blocked),tuple(reasons))
