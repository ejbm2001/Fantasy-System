"""Ingest source-verified actual player fantasy points as immutable evidence."""
import json,math
from datetime import datetime,UTC
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.db.models import EvidenceRow,SourceRegistryRow
from app.services.integrity_firewall import EvidenceCategory,hash_payload

def ingest_actual_player_stats(session:Session,*,provider:str,player_id:str,season:int,week:int,
        season_type:str,scoring_format:str,actual_points:float,source_record_id:str,
        retrieved_at:datetime,source_url:str)->EvidenceRow:
    if not all(isinstance(x,str) and x.strip() for x in (provider,player_id,season_type,scoring_format,source_record_id,source_url)):
        raise ValueError("actual-stat identity and provenance fields are required")
    if retrieved_at.tzinfo is None or retrieved_at.utcoffset() is None:raise ValueError("retrieved_at must be timezone-aware")
    if season<2000 or not 1<=week<=22 or season_type not in {"REG","PRE","POST"}:raise ValueError("actual-stat game identity is invalid")
    if not isinstance(actual_points,(int,float)) or not math.isfinite(float(actual_points)):raise ValueError("actual points must be finite")
    source=session.scalar(select(SourceRegistryRow).where(SourceRegistryRow.provider_key==provider))
    if source is None or not source.enabled or EvidenceCategory.ACTUAL_STATS.value not in (source.supported_categories or []):
        raise PermissionError("provider is not enabled for actual player stats")
    payload={"player_id":player_id,"season":season,"week":week,"season_type":season_type,
             "scoring_format":scoring_format,"actual_points":float(actual_points)}
    encoded=json.dumps(payload,sort_keys=True,separators=(",",":"))
    row=EvidenceRow(entity_id=player_id,category=EvidenceCategory.ACTUAL_STATS.value,value=encoded,
        provider=provider,state="verified",source_url=source_url,source_record_id=source_record_id,
        payload_sha256=hash_payload(encoded.encode()),retrieved_at=retrieved_at)
    session.add(row);session.flush();return row
