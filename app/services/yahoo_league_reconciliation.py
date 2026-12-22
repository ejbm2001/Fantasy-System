"""Reconcile live Yahoo league, team, roster, matchup, and player-availability facts."""
import hashlib,json
from datetime import UTC,datetime,timedelta
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.db.models import ConflictRow,EvidenceRow,LeagueProfileRow
from app.services.league_truth_lock import TruthEvidence
from app.services.league_truth_reconciliation import reconcile_league_profile
from app.services.yahoo_api import fetch_yahoo_league,fetch_yahoo_league_teams,fetch_yahoo_league_scoreboard,fetch_yahoo_team_roster
from app.services.yahoo_import import extract_yahoo_league_team_refs
from app.services.yahoo_roster import parse_yahoo_roster_players
from app.services.roster_eligibility import persist_authenticated_yahoo_roster

def _walk(value):
    if isinstance(value,dict):
        yield value
        for child in value.values():yield from _walk(child)
    elif isinstance(value,list):
        for child in value:yield from _walk(child)

def _league_config(payload):
    league=next((x for x in _walk(payload) if x.get("league_key") and ".l." in str(x.get("league_key"))),None)
    if league is None:raise ValueError("Yahoo league identity is missing")
    settings=league.get("settings") if isinstance(league.get("settings"),dict) else {}
    config={"league_name":league.get("name"),"scoring_settings":settings.get("scoring_type"),
        "roster_positions":settings.get("roster_positions"),"settings":settings,
        "league_key":str(league["league_key"])}
    digest=hashlib.sha256(json.dumps(config,sort_keys=True,separators=(",",":"),default=str).encode()).hexdigest()
    return league,config,digest

def _opponent_from_scoreboard(payload:dict,team_id:str)->str|None:
    for item in _walk(payload):
        raw=item.get("matchup")
        if isinstance(raw,dict):matchups=[raw]
        elif isinstance(raw,list):matchups=raw
        else:continue
        for matchup in matchups:
            ids=[]
            for child in _walk(matchup):
                key=child.get("team_key")
                if key and ".t." in str(key):
                    tid=str(key).split(".t.")[-1]
                    if tid.isdigit() and tid not in ids:ids.append(tid)
            if team_id in ids:
                opponents=[x for x in ids if x!=team_id]
                if len(opponents)==1:return opponents[0]
    return None

def reconcile_yahoo_league_profile(session:Session,*,owner_id:str,profile:LeagueProfileRow,
        access_token:str,week:int,now:datetime|None=None)->dict:
    now=now or datetime.now(UTC)
    if profile.owner_id!=owner_id or profile.provider!="yahoo":raise PermissionError("league profile is outside authenticated Yahoo tenant")
    if not profile.provider_team_id or not profile.provider_user_id:raise ValueError("Yahoo team and account identity are required")
    if now.tzinfo is None or now.utcoffset() is None:raise ValueError("now must be timezone-aware")
    if not 1<=week<=22:raise ValueError("week must be between 1 and 22")
    league_key=f"nfl.l.{profile.provider_league_id}"
    league_payload=fetch_yahoo_league(access_token,league_key)
    team_payload=fetch_yahoo_league_teams(access_token,league_key)
    scoreboard=fetch_yahoo_league_scoreboard(access_token,league_key,week)
    roster_payload=fetch_yahoo_team_roster(access_token,league_key,profile.provider_team_id)
    league,config,digest=_league_config(league_payload)
    team_refs=extract_yahoo_league_team_refs(team_payload)
    team_ids={x["team_id"] for x in team_refs}
    team_matches=profile.provider_team_id in team_ids
    league_matches=str(league.get("league_id") or str(league.get("league_key")).split(".l.")[-1])==profile.provider_league_id
    players=parse_yahoo_roster_players(session,roster_payload)
    persisted=persist_authenticated_yahoo_roster(session,owner_id=owner_id,profile=profile,players=players,retrieved_at=now)
    player_ids=[p.canonical_player_id for p in players]
    opponent_id=_opponent_from_scoreboard(scoreboard,profile.provider_team_id)
    facts=[
      TruthEvidence("league_identity",profile.provider_league_id,"verified" if league_matches else "conflicted","yahoo_fantasy_api",now,profile.provider_league_id,profile.provider_team_id,profile.season),
      TruthEvidence("team_identity",profile.provider_team_id,"verified" if team_matches else "conflicted","yahoo_fantasy_api",now,profile.provider_league_id,profile.provider_team_id,profile.season),
      TruthEvidence("scoring_settings",{"configuration_hash":digest,"settings":config["settings"]},"verified" if digest==profile.configuration_hash else "conflicted","yahoo_fantasy_api",now,profile.provider_league_id,profile.provider_team_id,profile.season),
      TruthEvidence("roster",{"team_id":profile.provider_team_id,"player_ids":player_ids},"verified","yahoo_fantasy_api",now,profile.provider_league_id,profile.provider_team_id,profile.season),
    ]
    if opponent_id:
        facts.append(TruthEvidence("opponent",{"opponent_team_id":opponent_id,"week":week},"verified","yahoo_fantasy_api",now,profile.provider_league_id,profile.provider_team_id,profile.season))
    statuses=[];status_times=[];status_sources=[];availability_complete=True
    for player_id in player_ids:
        player_status={}
        for category in ("injury","game_status"):
            row=session.scalar(select(EvidenceRow).where(EvidenceRow.entity_id==player_id,
                EvidenceRow.category==category).order_by(EvidenceRow.retrieved_at.desc()))
            if row is None or row.state!="verified" or not row.source_record_id:
                availability_complete=False;break
            stamp=row.retrieved_at.replace(tzinfo=UTC) if row.retrieved_at.tzinfo is None else row.retrieved_at
            conflict=session.scalar(select(ConflictRow.id).where(ConflictRow.entity_id==player_id,ConflictRow.category==category))
            if conflict is not None or stamp>now or now-stamp>timedelta(minutes=15):
                availability_complete=False;break
            player_status[category]=row.value;status_times.append(stamp);status_sources.append(row.provider)
        if not availability_complete:break
        statuses.append({"player_id":player_id,"injury":player_status["injury"],"game_status":player_status["game_status"]})
    if availability_complete and statuses:
        facts.append(TruthEvidence("availability",{"players":statuses},"verified","+".join(sorted(set(status_sources))),min(status_times),profile.provider_league_id,profile.provider_team_id,profile.season))
    updated,audit=reconcile_league_profile(session,owner_id=owner_id,profile=profile,evidence=facts,as_of=now)
    return {"league_id":profile.provider_league_id,"team_id":profile.provider_team_id,
        "opponent_team_id":opponent_id,"roster_player_count":len(persisted),
        "availability_evidence_complete":availability_complete,
        "verification_state":updated.verification_state,"status":audit.status,
        "verified_fields":audit.verified_fields,"missing_fields":audit.missing_fields,
        "blocked_reasons":audit.blocked_reasons,"reconciliation_id":audit.id}
