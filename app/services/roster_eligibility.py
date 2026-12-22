"""Tenant- and league-scoped Yahoo roster persistence and lineup eligibility."""
from datetime import UTC,datetime,timedelta
import json
from sqlalchemy import delete, select
from sqlalchemy.orm import Session
from app.db.models import EvidenceRow,LeagueProfileRow,YahooRosterPlayerRow

def is_lineup_slot_configured(configuration:dict,lineup_slot:str)->bool:
    if not isinstance(configuration,dict) or not lineup_slot:return False
    positions=configuration.get("roster_positions")
    if positions is None:positions=configuration.get("settings",{}).get("roster_positions") if isinstance(configuration.get("settings"),dict) else None
    if isinstance(positions,dict):positions=list(positions.keys())
    if not isinstance(positions,list):return False
    normalized=set()
    for item in positions:
        if isinstance(item,str):normalized.add(item.upper())
        elif isinstance(item,dict):
            name=item.get("position") or item.get("position_type") or item.get("name")
            if name:normalized.add(str(name).upper())
    return lineup_slot.upper() in normalized

def persist_authenticated_yahoo_roster(session:Session,*,owner_id:str,profile:LeagueProfileRow,
        players:list,retrieved_at:datetime,max_age:timedelta=timedelta(minutes=30))->list[YahooRosterPlayerRow]:
    if profile.owner_id!=owner_id or profile.provider!="yahoo":raise PermissionError("roster profile is outside authenticated Yahoo tenant")
    if not profile.provider_team_id:raise ValueError("Yahoo team identity is missing")
    if retrieved_at.tzinfo is None or retrieved_at.utcoffset() is None:raise ValueError("retrieved_at must be timezone-aware")
    if not players:raise ValueError("empty Yahoo roster cannot replace a prior snapshot")
    # A complete provider response replaces the current roster snapshot; players absent
    # from the new snapshot must not remain eligible from an older response.
    session.execute(delete(YahooRosterPlayerRow).where(
        YahooRosterPlayerRow.owner_id==owner_id,
        YahooRosterPlayerRow.league_id==profile.provider_league_id,
        YahooRosterPlayerRow.team_id==profile.provider_team_id,
        YahooRosterPlayerRow.season==profile.season,
    ))
    persisted=[]
    for player in players:
        if not player.canonical_player_id or not player.eligible_positions:raise ValueError("roster player identity or eligible positions are incomplete")
        row=session.scalar(select(YahooRosterPlayerRow).where(
            YahooRosterPlayerRow.owner_id==owner_id,YahooRosterPlayerRow.league_id==profile.provider_league_id,
            YahooRosterPlayerRow.team_id==profile.provider_team_id,YahooRosterPlayerRow.season==profile.season,
            YahooRosterPlayerRow.canonical_player_id==player.canonical_player_id))
        if row is None:
            row=YahooRosterPlayerRow(owner_id=owner_id,league_id=profile.provider_league_id,
                team_id=profile.provider_team_id,season=profile.season,canonical_player_id=player.canonical_player_id,
                eligible_positions=list(player.eligible_positions),selected_position=player.selected_position,
                verification_state="verified",retrieved_at=retrieved_at)
            session.add(row)
        else:
            row.eligible_positions=list(player.eligible_positions);row.selected_position=player.selected_position
            row.verification_state="verified";row.retrieved_at=retrieved_at
        persisted.append(row)
    session.flush()
    return persisted

def evaluate_lineup_eligibility(session:Session,*,owner_id:str,provider:str,league_id:str,
        season:int,player_ids:list[str],lineup_slot:str,now:datetime|None=None,
        max_age:timedelta=timedelta(minutes=30))->dict[str,dict]:
    now=now or datetime.now(UTC)
    if now.tzinfo is None or now.utcoffset() is None:raise ValueError("now must be timezone-aware")
    profile=session.scalar(select(LeagueProfileRow).where(
        LeagueProfileRow.owner_id==owner_id,LeagueProfileRow.provider==provider,
        LeagueProfileRow.provider_league_id==league_id,LeagueProfileRow.season==season))
    if profile is None or not profile.provider_team_id:
        return {player_id:{"status":"block","reasons":["authenticated league team profile is missing"],"verified_position":None,"eligible_positions":[]} for player_id in player_ids}
    rows=session.scalars(select(YahooRosterPlayerRow).where(
        YahooRosterPlayerRow.owner_id==owner_id,YahooRosterPlayerRow.league_id==league_id,
        YahooRosterPlayerRow.team_id==profile.provider_team_id,YahooRosterPlayerRow.season==season,
        YahooRosterPlayerRow.canonical_player_id.in_(list(set(player_ids))))).all()
    indexed={row.canonical_player_id:row for row in rows}
    results={}
    for player_id in player_ids:
        row=indexed.get(player_id);reasons=[]
        if row is None:reasons.append("player is not on the authenticated Yahoo roster")
        else:
            retrieved=row.retrieved_at
            if retrieved.tzinfo is None:retrieved=retrieved.replace(tzinfo=UTC)
            if row.verification_state!="verified":reasons.append("roster membership is not verified")
            if retrieved>now or now-retrieved>max_age:reasons.append("roster snapshot is stale")
            if lineup_slot.upper() not in {str(x).upper() for x in row.eligible_positions}:reasons.append("player is not eligible for requested lineup slot")
        results[player_id]={"status":"block" if reasons else "allow","reasons":reasons,
            "verified_position":row.selected_position if row and row.selected_position else row.eligible_positions[0] if row and row.eligible_positions else None,
            "eligible_positions":list(row.eligible_positions) if row else []}
    return results

def evaluate_waiver_transaction(session:Session,*,owner_id:str,league_id:str,season:int,
        add_player_id:str,drop_player_id:str,now:datetime|None=None,
        roster_max_age:timedelta=timedelta(minutes=30),
        pool_max_age:timedelta=timedelta(hours=1))->dict:
    """Require the drop player on the current roster and add player in the fresh Yahoo FA pool."""
    now=now or datetime.now(UTC)
    if now.tzinfo is None or now.utcoffset() is None:raise ValueError("now must be timezone-aware")
    profile=session.scalar(select(LeagueProfileRow).where(LeagueProfileRow.owner_id==owner_id,
        LeagueProfileRow.provider=="yahoo",LeagueProfileRow.provider_league_id==league_id,
        LeagueProfileRow.season==season))
    reasons=[]
    if profile is None or not profile.provider_team_id:return {"eligible":False,"reasons":["authenticated Yahoo team profile is missing"]}
    if profile.verification_state!="verified":reasons.append("league truth profile is not verified")
    roster=session.scalars(select(YahooRosterPlayerRow).where(YahooRosterPlayerRow.owner_id==owner_id,
        YahooRosterPlayerRow.league_id==league_id,YahooRosterPlayerRow.team_id==profile.provider_team_id,
        YahooRosterPlayerRow.season==season,YahooRosterPlayerRow.canonical_player_id.in_([add_player_id,drop_player_id]))).all()
    indexed={r.canonical_player_id:r for r in roster}
    add_roster=indexed.get(add_player_id);drop_roster=indexed.get(drop_player_id)
    if add_roster is not None:reasons.append("add candidate is already on the authenticated roster")
    if drop_roster is None:reasons.append("drop candidate is not on the authenticated roster")
    elif drop_roster.verification_state!="verified":reasons.append("drop candidate roster membership is not verified")
    elif (now-(drop_roster.retrieved_at.replace(tzinfo=UTC) if drop_roster.retrieved_at.tzinfo is None else drop_roster.retrieved_at))>roster_max_age:reasons.append("drop candidate roster snapshot is stale")
    available=session.scalar(select(EvidenceRow).where(EvidenceRow.entity_id==add_player_id,
        EvidenceRow.category=="transaction",EvidenceRow.provider=="yahoo",
        EvidenceRow.state=="verified").order_by(EvidenceRow.retrieved_at.desc()))
    if available is None:reasons.append("add candidate is not present in verified Yahoo free-agent evidence")
    else:
        stamp=available.retrieved_at.replace(tzinfo=UTC) if available.retrieved_at.tzinfo is None else available.retrieved_at
        try:payload=json.loads(available.value)
        except (ValueError,TypeError):payload={}
        if stamp>now or now-stamp>pool_max_age:reasons.append("Yahoo free-agent evidence is stale")
        if payload.get("available") is not True or payload.get("league_id")!=league_id or payload.get("season")!=season:
            reasons.append("Yahoo free-agent evidence does not confirm availability in this league")
    return {"eligible":not reasons,"reasons":reasons,"team_id":profile.provider_team_id}
