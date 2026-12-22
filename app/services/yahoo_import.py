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
