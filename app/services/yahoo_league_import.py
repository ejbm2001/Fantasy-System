"""Import a bounded Yahoo league settings snapshot without overstating verification."""
import hashlib,json
from datetime import datetime,UTC
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.db.models import LeagueProfileRow

def _walk(value):
    if isinstance(value,dict):
        yield value
        for child in value.values():yield from _walk(child)
    elif isinstance(value,list):
        for child in value:yield from _walk(child)

def import_yahoo_league_snapshot(session:Session,*,owner_id:str,provider_user_id:str,
        payload:dict,retrieved_at:datetime,provider_team_id:str|None=None)->LeagueProfileRow:
    if not owner_id.strip() or not provider_user_id.strip():raise ValueError("tenant and Yahoo identity are required")
    if retrieved_at.tzinfo is None or retrieved_at.utcoffset() is None:raise ValueError("retrieved_at must be timezone-aware")
    league=next((x for x in _walk(payload) if x.get("league_key") and ".l." in str(x["league_key"])),None)
    if league is None:raise ValueError("Yahoo response does not contain a league identity")
    league_key=str(league["league_key"]);league_id=str(league.get("league_id") or league_key.split(".l.")[-1])
    season_raw=league.get("season")
    try:season=int(season_raw)
    except (ValueError,TypeError):raise ValueError("Yahoo league season is missing or invalid")
    settings_obj=league.get("settings")
    if not isinstance(settings_obj,dict):settings_obj={}
    configuration={"league_name":league.get("name"),"scoring_settings":settings_obj.get("scoring_type"),"roster_positions":settings_obj.get("roster_positions"),"settings":settings_obj,"league_key":league_key}
    canonical=json.dumps(configuration,sort_keys=True,separators=(",",":"),default=str)
    digest=hashlib.sha256(canonical.encode()).hexdigest()
    verified=bool(settings_obj.get("scoring_type") and settings_obj.get("roster_positions"))
    row=session.scalar(select(LeagueProfileRow).where(LeagueProfileRow.owner_id==owner_id,LeagueProfileRow.provider=="yahoo",LeagueProfileRow.provider_league_id==league_id,LeagueProfileRow.season==season))
    if row is None:
        row=LeagueProfileRow(owner_id=owner_id,provider="yahoo",provider_user_id=provider_user_id,provider_league_id=league_id,provider_team_id=provider_team_id,season=season,configuration=configuration,configuration_hash=digest,verification_state="partial",retrieved_at=retrieved_at)
        session.add(row)
    else:
        if row.provider_user_id not in (None,provider_user_id):raise ValueError("Yahoo league identity belongs to another linked provider account")
        row.provider_user_id=provider_user_id;row.provider_team_id=provider_team_id or row.provider_team_id;row.configuration=configuration;row.configuration_hash=digest;row.verification_state="partial";row.retrieved_at=retrieved_at
    session.flush()
    # Yahoo's snapshot alone is not considered fully reconciled; separate cross-checks must promote it.
    return row
