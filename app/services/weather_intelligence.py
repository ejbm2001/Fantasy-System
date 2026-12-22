"""Stadium/weather context and kicker-specific safety gate; no automatic point adjustments."""
from dataclasses import dataclass
from datetime import datetime
@dataclass(frozen=True)
class WeatherSnapshot:
    venue_id:str
    wind_mph:float
    gust_mph:float
    temperature_f:float
    precipitation_probability:float
    roof_status:str
    source:str
    retrieved_at:datetime
    state:str="verified"
@dataclass(frozen=True)
class KickerWeatherGate:
    status:str
    reasons:tuple[str,...]
    wind_mph:float
    gust_mph:float
    decision_eligible:bool=False
def evaluate_kicker_weather(weather:WeatherSnapshot,*,as_of:datetime,max_age_hours:int=6)->KickerWeatherGate:
    if as_of.tzinfo is None or weather.retrieved_at.tzinfo is None:raise ValueError("timestamps must be timezone-aware")
    if weather.state!="verified" or not weather.source.strip() or weather.retrieved_at>as_of or (as_of-weather.retrieved_at).total_seconds()>max_age_hours*3600:raise ValueError("weather evidence is stale or unverified")
    if not 0<=weather.precipitation_probability<=1 or min(weather.wind_mph,weather.gust_mph)<0:raise ValueError("weather metrics are invalid")
    if weather.roof_status.lower() in {"dome","closed"}:return KickerWeatherGate("clear",(),weather.wind_mph,weather.gust_mph)
    reasons=[]
    if weather.wind_mph>=18:reasons.append("sustained wind at or above 18 mph")
    if weather.gust_mph>=25:reasons.append("gusts at or above 25 mph")
    if weather.temperature_f<=20:reasons.append("temperature at or below 20 F")
    if weather.precipitation_probability>=.65:reasons.append("high precipitation probability")
    return KickerWeatherGate("caution" if reasons else "clear",tuple(reasons),weather.wind_mph,weather.gust_mph)
