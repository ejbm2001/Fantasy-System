"""Yahoo OAuth authorization-code lifecycle with one-time tenant-bound state."""
from __future__ import annotations
from datetime import UTC,datetime,timedelta
from urllib.parse import urlencode
import httpx
from app.core.config import secret_value
from app.services.oauth_state import issue_oauth_state,consume_oauth_state,InvalidOAuthState
from app.services.oauth_token_vault import store_oauth_tokens,load_oauth_tokens,TokenVaultUnavailable

class YahooOAuthError(RuntimeError): pass
_AUTHORIZE="https://api.login.yahoo.com/oauth2/request_auth"
_TOKEN="https://api.login.yahoo.com/oauth2/get_token"
_USERINFO="https://fantasysports.yahooapis.com/fantasy/v2/users;use_login=1"

def _credentials(settings):
    client_id=secret_value(settings.yahoo_client_id);client_secret=secret_value(settings.yahoo_client_secret)
    redirect=settings.yahoo_redirect_uri
    if not client_id or not client_secret or not redirect: raise YahooOAuthError("Yahoo OAuth client credentials and redirect URI must be configured")
    return client_id,client_secret,redirect

def build_yahoo_authorization_url(session,*,owner_id:str,settings)->str:
    client_id,_,redirect=_credentials(settings)
    state=issue_oauth_state(session,owner_id=owner_id,provider="yahoo")
    params={"client_id":client_id,"redirect_uri":redirect,"response_type":"code","language":"en-us","state":state}
    return _AUTHORIZE+"?"+urlencode(params)

def _post_token(*,code=None,refresh_token=None,settings):
    client_id,client_secret,redirect=_credentials(settings)
    data={"redirect_uri":redirect}
    if code:data.update({"grant_type":"authorization_code","code":code})
    elif refresh_token:data.update({"grant_type":"refresh_token","refresh_token":refresh_token})
    else:raise YahooOAuthError("authorization code or refresh token is required")
    try:
        response=httpx.post(_TOKEN,data=data,auth=(client_id,client_secret),timeout=20)
        response.raise_for_status();payload=response.json()
    except (httpx.HTTPError,ValueError) as exc:raise YahooOAuthError("Yahoo token exchange failed") from exc
    if not isinstance(payload,dict) or not isinstance(payload.get("access_token"),str):raise YahooOAuthError("Yahoo token response is incomplete")
    expires_in=payload.get("expires_in",3600)
    if isinstance(expires_in,bool) or not isinstance(expires_in,(int,float)) or not 0<expires_in<=86400:raise YahooOAuthError("Yahoo token expiry is invalid")
    payload["expires_at"]=datetime.now(UTC)+timedelta(seconds=int(expires_in))
    payload["scopes"]=str(payload.get("xoauth_yahoo_guid") or "").split() if payload.get("scope") is None else str(payload["scope"]).split()
    return payload

def _fetch_provider_user_id(access_token:str)->str:
    from app.services.yahoo_api import fetch_yahoo_user_identity
    identity=fetch_yahoo_user_identity(access_token)
    def walk(value):
        if isinstance(value,dict):
            yield value
            for child in value.values(): yield from walk(child)
        elif isinstance(value,list):
            for child in value: yield from walk(child)
    user=next((item for item in walk(identity) if item.get("guid") or item.get("user_id")),{})
    value=user.get("guid") or user.get("user_id")
    if not value:raise YahooOAuthError("Yahoo identity response did not include a stable user identifier")
    return str(value)

def complete_yahoo_oauth_callback(session,*,state:str,code:str,settings)->str:
    owner_id=consume_oauth_state(session,state=state,provider="yahoo")
    tokens=_post_token(code=code,settings=settings)
    provider_user_id=_fetch_provider_user_id(tokens["access_token"])
    store_oauth_tokens(session,owner_id=owner_id,provider="yahoo",provider_user_id=provider_user_id,tokens=tokens,settings=settings)
    return provider_user_id

def consume_denied_yahoo_authorization(session,*,state:str,settings)->str:
    # Consume the same one-time capability even when the user denies consent.
    return consume_oauth_state(session,state=state,provider="yahoo")

def refresh_yahoo_access_token(session,*,owner_id:str,provider_user_id:str,settings)->dict:
    stored=load_oauth_tokens(session,owner_id=owner_id,provider="yahoo",provider_user_id=provider_user_id,settings=settings)
    if not stored or not stored.get("refresh_token"):raise YahooOAuthError("Yahoo refresh token is unavailable; reconnect required")
    payload=_post_token(refresh_token=stored["refresh_token"],settings=settings)
    payload.setdefault("refresh_token",stored["refresh_token"])
    store_oauth_tokens(session,owner_id=owner_id,provider="yahoo",provider_user_id=provider_user_id,tokens=payload,settings=settings)
    return payload
