"""Tenant-scoped league truth reconciliation and immutable audit trail."""
import hashlib,json
from datetime import datetime
from sqlalchemy.orm import Session
from app.db.models import LeagueProfileRow,LeagueTruthReconciliationRow
from app.services.league_truth_lock import LeagueTruthRequest,TruthEvidence,evaluate_league_truth,TruthGateStatus

def reconcile_league_profile(session:Session,*,owner_id:str,profile:LeagueProfileRow,
        evidence:list[TruthEvidence],as_of:datetime)->tuple[LeagueProfileRow,LeagueTruthReconciliationRow]:
    if profile.owner_id!=owner_id:raise PermissionError("league profile is outside authenticated tenant")
    if not profile.provider_team_id:raise ValueError("league profile has no authenticated team identity")
    if as_of.tzinfo is None or as_of.utcoffset() is None:raise ValueError("as_of must be timezone-aware")
    request=LeagueTruthRequest(league_id=profile.provider_league_id,team_id=profile.provider_team_id,season=profile.season,as_of=as_of)
    assessment=evaluate_league_truth(request,evidence)
    provenance=[{"field":f,"source":s,"retrieved_at":t} for f,s,t in assessment.provenance]
    payload={"owner_id":owner_id,"provider":profile.provider,"league_id":profile.provider_league_id,
        "team_id":profile.provider_team_id,"season":profile.season,"status":assessment.status.value,
        "verified_fields":list(assessment.verified_fields),"missing_fields":list(assessment.missing_fields),
        "blocked_reasons":list(assessment.blocked_reasons),"provenance":provenance,"as_of":as_of.isoformat()}
    digest=hashlib.sha256(json.dumps(payload,sort_keys=True,separators=(",",":")).encode()).hexdigest()
    row=LeagueTruthReconciliationRow(owner_id=owner_id,provider=profile.provider,league_id=profile.provider_league_id,
        team_id=profile.provider_team_id,season=profile.season,status=assessment.status.value,
        verified_fields=list(assessment.verified_fields),missing_fields=list(assessment.missing_fields),
        blocked_reasons=list(assessment.blocked_reasons),provenance=provenance,
        reconciliation_digest=digest,reconciled_at=as_of)
    session.add(row)
    profile.verification_state="verified" if assessment.status is TruthGateStatus.ALLOW else "partial"
    if assessment.status is TruthGateStatus.ALLOW:profile.retrieved_at=as_of
    session.flush()
    return profile,row
