"""Persist Yahoo free-agent pool evidence through explicit player crosswalks."""
import json
from datetime import datetime
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.db.models import EvidenceRow,LeagueProfileRow,NFLPlayerRow,PlayerCrosswalkRow
from app.services.integrity_firewall import EvidenceCategory,hash_payload

def ingest_yahoo_free_agents(session:Session,*,owner_id:str,profile:LeagueProfileRow,
        player_refs:list[dict],retrieved_at:datetime)->dict:
    if profile.owner_id!=owner_id or profile.provider!="yahoo":raise PermissionError("league profile is outside authenticated Yahoo tenant")
    if retrieved_at.tzinfo is None or retrieved_at.utcoffset() is None:raise ValueError("retrieved_at must be timezone-aware")
    if not player_refs:raise ValueError("Yahoo free-agent response contains no players")
    available=[];unmapped=[]
    for ref in player_refs:
        provider_id=str(ref.get("player_id") or "")
        if not provider_id:continue
        crosswalk=session.scalar(select(PlayerCrosswalkRow).where(PlayerCrosswalkRow.provider=="yahoo",PlayerCrosswalkRow.provider_player_id==provider_id))
        if crosswalk is None or session.get(NFLPlayerRow,crosswalk.canonical_player_id) is None:
            unmapped.append(provider_id);continue
        canonical_id=crosswalk.canonical_player_id
        payload={"player_id":canonical_id,"available":True,"status":"free_agent",
                 "league_id":profile.provider_league_id,"season":profile.season,
                 "eligible_positions":list(ref.get("eligible_positions") or [])}
        encoded=json.dumps(payload,sort_keys=True,separators=(",",":"))
        record_id=f"yahoo-fa:{profile.provider_league_id}:{provider_id}"
        row=session.scalar(select(EvidenceRow).where(EvidenceRow.entity_id==canonical_id,
            EvidenceRow.category==EvidenceCategory.TRANSACTION.value,EvidenceRow.provider=="yahoo",
            EvidenceRow.source_record_id==record_id))
        if row is None:
            row=EvidenceRow(entity_id=canonical_id,category=EvidenceCategory.TRANSACTION.value,
                value=encoded,provider="yahoo",state="verified",
                source_url="https://fantasysports.yahooapis.com/fantasy/v2",
                source_record_id=record_id,payload_sha256=hash_payload(encoded.encode()),
                retrieved_at=retrieved_at)
            session.add(row)
        else:
            row.value=encoded;row.state="verified";row.payload_sha256=hash_payload(encoded.encode());row.retrieved_at=retrieved_at
        available.append({"player_id":canonical_id,"name":ref.get("name"),
                          "eligible_positions":payload["eligible_positions"]})
    session.flush()
    return {"retrieved_at":retrieved_at,"available":available,
            "unmapped_provider_player_ids":sorted(set(unmapped))}
