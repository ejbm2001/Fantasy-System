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
    by_field={item.field:item for item in evidence}
    semantic_reasons=[]
    if by_field.get("league_identity") and by_field["league_identity"].value!=profile.provider_league_id:
        semantic_reasons.append("league_identity: value does not match imported provider league ID")
    if by_field.get("team_identity") and by_field["team_identity"].value!=profile.provider_team_id:
        semantic_reasons.append("team_identity: value does not match authenticated provider team ID")
    scoring=by_field.get("scoring_settings")
    if scoring and (not isinstance(scoring.value,dict) or scoring.value.get("configuration_hash")!=profile.configuration_hash):
        semantic_reasons.append("scoring_settings: evidence does not match imported configuration fingerprint")
    roster=by_field.get("roster")
    if roster and (not isinstance(roster.value,dict) or roster.value.get("team_id")!=profile.provider_team_id or not roster.value.get("player_ids")):
        semantic_reasons.append("roster: authenticated team roster identity or player list is incomplete")
    opponent=by_field.get("opponent")
    if opponent and (not isinstance(opponent.value,dict) or not opponent.value.get("opponent_team_id") or opponent.value.get("opponent_team_id")==profile.provider_team_id):
        semantic_reasons.append("opponent: opponent team identity is missing or mismatched")
    availability=by_field.get("availability")
    if availability:
        value=availability.value
        if isinstance(value,dict) and isinstance(value.get("players"),list):
            players=value["players"]
            if not players or any(not p.get("player_id") or p.get("injury") in (None,"not_reported","unknown") or p.get("game_status") in (None,"not_reported","unknown") for p in players):
                semantic_reasons.append("availability: one or more roster player statuses are not established")
        elif not isinstance(value,dict) or not value.get("player_id") or value.get("status") in (None,"unknown","not_reported"):
            semantic_reasons.append("availability: player status is not established")
    allowed=assessment.status is TruthGateStatus.ALLOW and not semantic_reasons
    status="allow" if allowed else "block"
    blocked_reasons=list(assessment.blocked_reasons)+semantic_reasons
    provenance=[{"field":f,"source":s,"retrieved_at":t} for f,s,t in assessment.provenance]
    payload={"owner_id":owner_id,"provider":profile.provider,"league_id":profile.provider_league_id,
        "team_id":profile.provider_team_id,"season":profile.season,"status":status,
        "verified_fields":list(assessment.verified_fields),"missing_fields":list(assessment.missing_fields),
        "blocked_reasons":blocked_reasons,"provenance":provenance,"as_of":as_of.isoformat()}
    digest=hashlib.sha256(json.dumps(payload,sort_keys=True,separators=(",",":")).encode()).hexdigest()
    row=LeagueTruthReconciliationRow(owner_id=owner_id,provider=profile.provider,league_id=profile.provider_league_id,
        team_id=profile.provider_team_id,season=profile.season,status=status,
        verified_fields=list(assessment.verified_fields),missing_fields=list(assessment.missing_fields),
        blocked_reasons=blocked_reasons,provenance=provenance,
        reconciliation_digest=digest,reconciled_at=as_of)
    session.add(row)
    profile.verification_state="verified" if allowed else "partial"
    if allowed:profile.retrieved_at=as_of
    session.flush()
    return profile,row
