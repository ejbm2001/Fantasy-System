"""Auditable user override record; preserves the original recommendation."""
from dataclasses import dataclass
from datetime import datetime
@dataclass(frozen=True)
class LineupOverride:
    owner_id:str
    league_id:str
    week:int
    lineup_slot:str
    original_player_id:str
    override_player_id:str
    reason:str
    authorized:bool
    created_at:datetime
def validate_lineup_override(value:LineupOverride)->dict:
    if not value.owner_id.strip() or not value.league_id.strip() or not value.lineup_slot.strip():raise ValueError("override tenant and league context are required")
    if value.original_player_id==value.override_player_id:raise ValueError("override must change the selected player")
    if not value.reason.strip() or not value.authorized:raise PermissionError("explicit authorized user override and reason are required")
    if value.created_at.tzinfo is None or value.created_at.utcoffset() is None:raise ValueError("override timestamp must be timezone-aware")
    return {"owner_id":value.owner_id,"league_id":value.league_id,"week":value.week,
        "lineup_slot":value.lineup_slot,"original_player_id":value.original_player_id,
        "override_player_id":value.override_player_id,"reason":value.reason,
        "authorized":True,"created_at":value.created_at.isoformat(),"original_recommendation_preserved":True}
