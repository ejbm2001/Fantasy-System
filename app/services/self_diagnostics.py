"""Non-invasive D.N.A. runtime diagnostics; reports blockers without exposing secrets."""
from dataclasses import dataclass
from datetime import UTC,datetime,timedelta
from sqlalchemy import func,select
from sqlalchemy.orm import Session
from app.db.models import ConflictRow,EvidenceRow,SourceRegistryRow
from app.core.config import secret_value
@dataclass(frozen=True)
class DiagnosticReport:
    status:str
    checks:dict[str,str]
    blockers:tuple[str,...]
    warnings:tuple[str,...]
def run_system_diagnostics(session:Session,*,settings,now:datetime|None=None,max_evidence_age:timedelta=timedelta(hours=24))->DiagnosticReport:
    now=now or datetime.now(UTC)
    if now.tzinfo is None or now.utcoffset() is None:raise ValueError("now must be timezone-aware")
    checks={};blockers=[];warnings=[]
    source_count=session.scalar(select(func.count()).select_from(SourceRegistryRow)) or 0
    enabled_count=session.scalar(select(func.count()).select_from(SourceRegistryRow).where(SourceRegistryRow.enabled.is_(True))) or 0
    checks["source_registry"]="ready" if enabled_count else "blocked"
    if not enabled_count:blockers.append("no provider sources are enabled")
    conflicts=session.scalar(select(func.count()).select_from(ConflictRow)) or 0
    checks["evidence_conflicts"]="clear" if conflicts==0 else "blocked"
    if conflicts:blockers.append(f"{conflicts} unresolved evidence conflicts exist")
    stale=0
    for row in session.scalars(select(EvidenceRow)).all():
        stamp=row.retrieved_at.replace(tzinfo=UTC) if row.retrieved_at.tzinfo is None else row.retrieved_at
        if stamp>now or now-stamp>max_evidence_age:stale+=1
    checks["evidence_freshness"]="clear" if stale==0 else "warning"
    if stale:warnings.append(f"{stale} evidence rows are stale or future-dated")
    checks["jwt_signing_key"]="configured" if secret_value(settings.jwt_secret) else "blocked"
    if checks["jwt_signing_key"]=="blocked":blockers.append("JWT signing key is not configured")
    checks["oauth_encryption_key"]="configured" if secret_value(settings.oauth_encryption_key) else "blocked"
    if checks["oauth_encryption_key"]=="blocked":blockers.append("OAuth encryption key is not configured")
    checks["yahoo_oauth"]="configured" if secret_value(settings.yahoo_client_id) and secret_value(settings.yahoo_client_secret) and settings.yahoo_redirect_uri else "external_blocker"
    if checks["yahoo_oauth"]!="configured":warnings.append("Yahoo OAuth credentials or redirect URI are not configured")
    checks["sportsdataio"]="configured" if secret_value(settings.sportsdataio_api_key) else "external_blocker"
    if checks["sportsdataio"]!="configured":warnings.append("SportsDataIO credentials are not configured; fixture replay remains available")
    checks["source_registry_count"]=str(source_count)
    return DiagnosticReport("blocked" if blockers else "warning" if warnings else "ready",checks,tuple(blockers),tuple(warnings))
