"""Resolve Yahoo roster players only through explicit canonical crosswalks."""
from pydantic import BaseModel,ConfigDict,Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.db.models import PlayerCrosswalkRow,NFLPlayerRow
class YahooRosterPlayer(BaseModel):
    model_config=ConfigDict(extra="forbid",frozen=True)
    provider_player_id:str=Field(min_length=1)
    canonical_player_id:str=Field(min_length=1)
    full_name:str=Field(min_length=1)
    position:str=Field(min_length=1)
    eligible_positions:list[str]
    selected_position:str|None=None

def _walk(value):
    if isinstance(value,dict):
        yield value
        for child in value.values():yield from _walk(child)
    elif isinstance(value,list):
        for child in value:yield from _walk(child)

def parse_yahoo_roster_players(session:Session,payload:dict)->list[YahooRosterPlayer]:
    players=[];seen=set()
    for item in _walk(payload):
        raw=item.get("player")
        if isinstance(raw,list):
            # Yahoo encodes player fields as a mixed list of dictionaries and values.
            flattened={}
            for part in raw:
                if isinstance(part,dict):flattened.update(part)
            item={**item,**flattened}
        provider_id=item.get("player_id")
        if provider_id is None:continue
        provider_id=str(provider_id)
        if provider_id in seen:continue
        seen.add(provider_id)
        crosswalk=session.scalar(select(PlayerCrosswalkRow).where(PlayerCrosswalkRow.provider=="yahoo",PlayerCrosswalkRow.provider_player_id==provider_id))
        if crosswalk is None:raise LookupError(f"Yahoo player {provider_id} has no canonical crosswalk")
        canonical=session.get(NFLPlayerRow,crosswalk.canonical_player_id)
        if canonical is None:raise LookupError("Yahoo player crosswalk references an unknown canonical player")
        eligible=item.get("eligible_positions") or item.get("eligible_position") or []
        if isinstance(eligible,str):eligible=[eligible]
        eligible=[str(x.get("position") or x.get("name") or "").upper() if isinstance(x,dict) else str(x).upper() for x in eligible if x]
        eligible=[x for x in eligible if x]
        selected=item.get("selected_position")
        if isinstance(selected,dict): selected=selected.get("position") or selected.get("name")
        players.append(YahooRosterPlayer(provider_player_id=provider_id,canonical_player_id=canonical.canonical_player_id,full_name=canonical.full_name,position=canonical.position,eligible_positions=eligible,selected_position=str(selected).upper() if selected else None))
    if not players:raise ValueError("Yahoo roster payload contains no resolvable players")
    return players
