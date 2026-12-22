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
