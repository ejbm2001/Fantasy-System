"""Canonical evidence categories, states, and payload hashing."""
from enum import Enum
import hashlib


class EvidenceCategory(str, Enum):
    PLAYER_IDENTITY = "player_identity"
    TEAM_ASSIGNMENT = "team_assignment"
    INJURY = "injury"
    GAME_STATUS = "game_status"
    TRANSACTION = "transaction"
    DEPTH_CHART = "depth_chart"
    PROJECTION = "projection"
    USAGE = "usage"
    OPPONENT = "opponent"
    DEFENSE = "defense"
    ACTUAL_STATS = "actual_stats"


class EvidenceState(str, Enum):
    VERIFIED = "verified"
    INFERRED = "inferred"
    NOT_REPORTED = "not_reported"
    NOT_DECLARED_INACTIVE = "not_declared_inactive"
    CONFLICTED = "conflicted"
    UNKNOWN = "unknown"


def hash_payload(payload: bytes) -> str:
    if not isinstance(payload, bytes):
        raise TypeError("payload must be bytes")
    return hashlib.sha256(payload).hexdigest()
