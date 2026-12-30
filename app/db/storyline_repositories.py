"""Persistence operations for the NFL storyline/source claim ledger."""
from __future__ import annotations
from datetime import UTC, datetime
from hashlib import sha256
from urllib.parse import urlsplit
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from app.db.models import NFLTeamRow, SourceClaimRelationRow, SourceClaimRow

NFL_TEAMS = (
("ARI","Arizona Cardinals","NFC","West"),("ATL","Atlanta Falcons","NFC","South"),
("BAL","Baltimore Ravens","AFC","North"),("BUF","Buffalo Bills","AFC","East"),
("CAR","Carolina Panthers","NFC","South"),("CHI","Chicago Bears","NFC","North"),
("CIN","Cincinnati Bengals","AFC","North"),("CLE","Cleveland Browns","AFC","North"),
("DAL","Dallas Cowboys","NFC","East"),("DEN","Denver Broncos","AFC","West"),
("DET","Detroit Lions","NFC","North"),("GB","Green Bay Packers","NFC","North"),
("HOU","Houston Texans","AFC","South"),("IND","Indianapolis Colts","AFC","South"),
("JAX","Jacksonville Jaguars","AFC","South"),("KC","Kansas City Chiefs","AFC","West"),
("LV","Las Vegas Raiders","AFC","West"),("LAC","Los Angeles Chargers","AFC","West"),
("LAR","Los Angeles Rams","NFC","West"),("MIA","Miami Dolphins","AFC","East"),
("MIN","Minnesota Vikings","NFC","North"),("NE","New England Patriots","AFC","East"),
("NO","New Orleans Saints","NFC","South"),("NYG","New York Giants","NFC","East"),
("NYJ","New York Jets","AFC","East"),("PHI","Philadelphia Eagles","NFC","East"),
("PIT","Pittsburgh Steelers","AFC","North"),("SF","San Francisco 49ers","NFC","West"),
("SEA","Seattle Seahawks","NFC","West"),("TB","Tampa Bay Buccaneers","NFC","South"),
("TEN","Tennessee Titans","AFC","South"),("WAS","Washington Commanders","NFC","East"),
)
EVIDENCE_CLASSES={"verified_fact","reported_fact","projection","opinion","rumor","correction"}
RELATION_TYPES={"corroborates","contradicts","corrects","republishes","updates"}

def _aware(value: datetime, field: str) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{field} must be timezone-aware")
    return value.astimezone(UTC)

def _fingerprint(source_key, publisher_url, author_name, subject_type, subject_id, claim_type, claim_text, published_at):
    parsed=urlsplit(publisher_url)
    if parsed.scheme not in {"http","https"} or not parsed.hostname:
        raise ValueError("publisher_url must be an absolute HTTP(S) URL")
    parts=(source_key.strip().lower(),parsed.hostname.lower().removeprefix("www."),
        (author_name or "").strip().casefold(),subject_type.strip().lower(),subject_id.strip(),
        claim_type.strip().lower()," ".join(claim_text.split()).casefold(),published_at.isoformat())
    return sha256("|".join(parts).encode("utf-8")).hexdigest()

def seed_nfl_teams(session: Session) -> int:
    count=0
    for abbreviation,name,conference,division in NFL_TEAMS:
        team_id=f"nfl_team:{abbreviation.lower()}"
        row=session.get(NFLTeamRow,team_id)
        values={"abbreviation":abbreviation,"full_name":name,"conference":conference,"division":division}
        if row is None:
            session.add(NFLTeamRow(team_id=team_id,aliases=[],**values)); count+=1
        elif any(getattr(row,key)!=value for key,value in values.items()):
            for key,value in values.items(): setattr(row,key,value)
            count+=1
    session.flush()
    return count

def store_source_claim(
    session: Session, *, source_key: str, publisher_name: str, publisher_url: str,
    author_name: str | None, subject_type: str, subject_id: str, claim_type: str,
    evidence_class: str, claim_text: str, published_at: datetime, captured_at: datetime,
    effective_at: datetime | None = None, forecast_probability: float | None = None,
    independence_cluster_id: str | None = None, correction_of_id: str | None = None,
    metadata_json: dict | None = None,
) -> SourceClaimRow:
    required=(source_key,publisher_name,publisher_url,subject_type,subject_id,claim_type,claim_text)
    if not all(v and v.strip() for v in required):
        raise ValueError("source, publisher, subject, claim type and claim text are required")
    if evidence_class not in EVIDENCE_CLASSES: raise ValueError("unsupported evidence class")
    published=_aware(published_at,"published_at"); captured=_aware(captured_at,"captured_at")
    if published>captured: raise ValueError("published_at cannot be after captured_at")
    effective=_aware(effective_at,"effective_at") if effective_at else None
    if forecast_probability is not None and (not isinstance(forecast_probability,(int,float)) or not 0<=forecast_probability<=1):
        raise ValueError("forecast_probability must be between 0 and 1")
    fingerprint=_fingerprint(source_key,publisher_url,author_name,subject_type,subject_id,claim_type,claim_text,published)
    existing=session.scalar(select(SourceClaimRow).where(SourceClaimRow.fingerprint==fingerprint))
    payload={"publisher_name":publisher_name.strip(),"publisher_url":publisher_url.strip(),
        "evidence_class":evidence_class,"captured_at":captured,"effective_at":effective,
        "forecast_probability":forecast_probability,"independence_cluster_id":independence_cluster_id,
        "correction_of_id":correction_of_id,"metadata_json":metadata_json or {}}
    if existing:
        if any(getattr(existing,k)!=v for k,v in payload.items()):
            raise ValueError("claim fingerprint already exists with different metadata")
        return existing
    if correction_of_id and session.get(SourceClaimRow,correction_of_id) is None:
        raise ValueError("correction target does not exist")
    row=SourceClaimRow(fingerprint=fingerprint,source_key=source_key.strip().lower(),
        publisher_name=publisher_name.strip(),publisher_url=publisher_url.strip(),
        author_name=author_name.strip() if author_name else None,subject_type=subject_type.strip().lower(),
        subject_id=subject_id.strip(),claim_type=claim_type.strip().lower(),evidence_class=evidence_class,
        claim_text=claim_text.strip(),published_at=published,captured_at=captured,effective_at=effective,
        forecast_probability=forecast_probability,independence_cluster_id=independence_cluster_id,
        correction_of_id=correction_of_id,metadata_json=metadata_json or {})
    try:
        with session.begin_nested():
            session.add(row); session.flush()
    except IntegrityError:
        concurrent=session.scalar(select(SourceClaimRow).where(SourceClaimRow.fingerprint==fingerprint))
        if concurrent is None: raise
        if concurrent.claim_text!=row.claim_text or concurrent.evidence_class!=row.evidence_class:
            raise ValueError("claim fingerprint collision with different content")
        return concurrent
    return row

def relate_source_claims(session: Session, *, claim_id: str, related_claim_id: str, relation_type: str) -> SourceClaimRelationRow:
    if claim_id==related_claim_id: raise ValueError("a claim cannot be related to itself")
    if relation_type not in RELATION_TYPES: raise ValueError("unsupported claim relation type")
    if session.get(SourceClaimRow,claim_id) is None or session.get(SourceClaimRow,related_claim_id) is None:
        raise ValueError("both claims must exist before linking them")
    existing=session.scalar(select(SourceClaimRelationRow).where(
        SourceClaimRelationRow.claim_id==claim_id,
        SourceClaimRelationRow.related_claim_id==related_claim_id,
        SourceClaimRelationRow.relation_type==relation_type))
    if existing: return existing
    row=SourceClaimRelationRow(claim_id=claim_id,related_claim_id=related_claim_id,relation_type=relation_type)
    session.add(row); session.flush(); return row

def list_source_claims_as_of(session: Session, *, as_of: datetime, subject_type: str | None=None,
    subject_id: str | None=None, source_key: str | None=None) -> list[SourceClaimRow]:
    cutoff=_aware(as_of,"as_of")
    query=select(SourceClaimRow).where(SourceClaimRow.published_at<=cutoff,SourceClaimRow.captured_at<=cutoff)
    if subject_type: query=query.where(SourceClaimRow.subject_type==subject_type.strip().lower())
    if subject_id: query=query.where(SourceClaimRow.subject_id==subject_id.strip())
    if source_key: query=query.where(SourceClaimRow.source_key==source_key.strip().lower())
    return list(session.scalars(query.order_by(SourceClaimRow.published_at,SourceClaimRow.id)).all())
