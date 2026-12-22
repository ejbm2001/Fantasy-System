"""Bounded synchronous Yahoo Fantasy Sports API client helpers."""
from __future__ import annotations
import httpx
_BASE="https://fantasysports.yahooapis.com/fantasy/v2"
class YahooAPIError(RuntimeError):pass

def _get(access_token:str,path:str)->dict:
    if not isinstance(access_token,str) or not access_token.strip():raise YahooAPIError("Yahoo access token is missing")
    url=_BASE+"/"+path.lstrip("/")
    try:
        response=httpx.get(url,headers={"Authorization":f"Bearer {access_token}","Accept":"application/json"},params={"format":"json"},timeout=20)
        if response.status_code in (401,403):raise YahooAPIError("Yahoo rejected the access token or Fantasy Sports API access is not approved")
        response.raise_for_status();data=response.json()
    except YahooAPIError:raise
    except (httpx.HTTPError,ValueError) as exc:raise YahooAPIError("Yahoo Fantasy Sports API request failed") from exc
    if not isinstance(data,dict):raise YahooAPIError("Yahoo API returned an invalid response")
    return data

def fetch_yahoo_user_identity(access_token:str)->dict:
    return _get(access_token,"users;use_login=1")

def fetch_yahoo_user_leagues(access_token:str,*,game_key:str="nfl")->dict:
    return _get(access_token,f"users;use_login=1/games;game_keys={game_key}/leagues")

def fetch_yahoo_user_teams(access_token:str,*,game_key:str="nfl")->dict:
    return _get(access_token,f"users;use_login=1/games;game_keys={game_key}/teams")

def fetch_yahoo_league(access_token:str,league_key:str)->dict:
    if not league_key.startswith("nfl.l.") and ".l." not in league_key:raise ValueError("invalid Yahoo league key")
    return _get(access_token,f"league/{league_key}")

def fetch_yahoo_team_roster(access_token:str,league_key:str,team_id:str)->dict:
    if not team_id or not team_id.isdigit():raise ValueError("Yahoo team ID must be numeric")
    return _get(access_token,f"league/{league_key}/team/{league_key.split('.l.')[0]}.t.{team_id}/roster")

def fetch_yahoo_league_teams(access_token:str,league_key:str)->dict:
    return _get(access_token,f"league/{league_key}/teams")

def fetch_yahoo_league_standings(access_token:str,league_key:str)->dict:
    return _get(access_token,f"league/{league_key}/standings")

def fetch_yahoo_league_scoreboard(access_token:str,league_key:str,week:int)->dict:
    if not 1<=week<=22:raise ValueError("week must be between 1 and 22")
    return _get(access_token,f"league/{league_key}/scoreboard;week={week}")

def fetch_yahoo_league_transactions(access_token:str,league_key:str,*,count:int=25,start:int=0)->dict:
    if not 1<=count<=100 or start<0:raise ValueError("transaction pagination is invalid")
    return _get(access_token,f"league/{league_key}/transactions;count={count};start={start}")

def fetch_yahoo_free_agents(access_token:str,league_key:str,*,position:str|None=None,count:int=25,start:int=0)->dict:
    if not 1<=count<=100 or start<0:raise ValueError("free-agent pagination is invalid")
    suffix=f";position={position.upper()}" if position else ""
    return _get(access_token,f"league/{league_key}/players;status=FA{suffix};count={count};start={start}")
