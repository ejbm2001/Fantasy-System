"""Conservative parsers for Yahoo nested Fantasy API response objects."""
def _walk(value):
    if isinstance(value,dict):
        yield value
        for child in value.values():yield from _walk(child)
    elif isinstance(value,list):
        for child in value:yield from _walk(child)

def extract_yahoo_league_refs(payload:dict)->list[dict]:
    found={}
    for item in _walk(payload):
        key=item.get("league_key")
        if not key:continue
        league_id=item.get("league_id") or str(key).split(".l.")[-1]
        name=item.get("name") or item.get("league_name") or str(key)
        if ".l." not in str(key):continue
        found[str(key)]={"league_key":str(key),"league_id":str(league_id),"name":str(name)}
    return list(found.values())

def extract_yahoo_user_team_ids(payload:dict)->dict[str,str]:
    result={}
    for item in _walk(payload):
        key=item.get("league_key");team_key=item.get("team_key")
        if not team_key or ".l." not in str(team_key) or ".t." not in str(team_key):continue
        league_key=str(key) if key and ".l." in str(key) else str(team_key).split(".t.")[0]
        league_id=league_key.split(".l.")[-1];team_id=str(team_key).split(".t.")[-1]
        if team_id.isdigit():result[league_id]=team_id
    return result

def extract_yahoo_league_team_refs(payload:dict)->list[dict]:
    found={}
    for item in _walk(payload):
        key=item.get("team_key")
        if not key or ".t." not in str(key) or ".l." not in str(key):continue
        league_key=str(key).split(".t.")[0]
        team_id=str(key).split(".t.")[-1]
        found[str(key)]={"team_key":str(key),"league_key":league_key,"league_id":league_key.split(".l.")[-1],"team_id":team_id,"name":item.get("name")}
    return list(found.values())

def extract_yahoo_free_agent_refs(payload:dict)->list[dict]:
    found={}
    for item in _walk(payload):
        raw=item.get("player")
        if isinstance(raw,list):
            flattened={}
            for part in raw:
                if isinstance(part,dict):flattened.update(part)
            item={**item,**flattened}
        player_id=item.get("player_id")
        if player_id is None:continue
        pid=str(player_id)
        eligible=item.get("eligible_positions") or []
        if isinstance(eligible,str):eligible=[eligible]
        positions=[str(x.get("position") or x.get("name") or "").upper() if isinstance(x,dict) else str(x).upper() for x in eligible]
        candidate={"player_id":pid,"name":item.get("name"),"eligible_positions":[x for x in positions if x]}
        if pid not in found or len(candidate["eligible_positions"])>len(found[pid]["eligible_positions"]):found[pid]=candidate
    return list(found.values())

def extract_yahoo_transactions(payload:dict)->list[dict]:
    found={}
    for item in _walk(payload):
        transaction_id=item.get("transaction_id")
        if transaction_id is None:continue
        tid=str(transaction_id)
        found[tid]={"transaction_id":tid,"type":item.get("type"),"status":item.get("status"),"timestamp":item.get("timestamp")}
    return list(found.values())
