"""Fail-closed player evidence gate for consequential decisions."""
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import Enum
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.db.models import EvidenceRow
from app.services.integrity_firewall import EvidenceCategory, EvidenceState

class GateStatus(str, Enum):
    ALLOW = "allow"
    BLOCK = "block"

@dataclass(frozen=True)
class PlayerGateResult:
    player_id: str
    status: GateStatus
    verified_categories: tuple[str, ...]
    reasons: tuple[str, ...]
    def model_dump(self, mode="python"):
        return {"player_id":self.player_id,"status":self.status.value,
                "verified_categories":list(self.verified_categories),"reasons":list(self.reasons)}

_REQUIRED = (EvidenceCategory.PLAYER_IDENTITY.value, EvidenceCategory.TEAM_ASSIGNMENT.value,
             EvidenceCategory.INJURY.value, EvidenceCategory.GAME_STATUS.value,
             EvidenceCategory.PROJECTION.value, EvidenceCategory.USAGE.value,
             EvidenceCategory.OPPONENT.value, EvidenceCategory.DEFENSE.value)

def evaluate_persisted_player_evidence(session: Session, player_ids: list[str], *,
                                       now: datetime | None = None,
                                       max_age: timedelta = timedelta(hours=24)) -> dict[str, PlayerGateResult]:
    now = now or datetime.now(UTC)
    if now.tzinfo is None or now.utcoffset() is None or max_age.total_seconds() <= 0:
        raise ValueError("timezone-aware time and positive evidence age are required")
    results={}
    for player_id in dict.fromkeys(player_ids):
        if not player_id.strip():
            raise ValueError("player identifiers must be non-empty")
        rows=session.scalars(select(EvidenceRow).where(
            EvidenceRow.entity_id==player_id,
            EvidenceRow.category.in_(_REQUIRED),
        ).order_by(EvidenceRow.retrieved_at.desc())).all()
        latest={}
        for row in rows:
            latest.setdefault(row.category,row)
        verified=[]; reasons=[]
        for category in _REQUIRED:
            row=latest.get(category)
            if row is None:
                reasons.append(f"{category}: missing")
                continue
            retrieved=row.retrieved_at
            if retrieved.tzinfo is None: retrieved=retrieved.replace(tzinfo=UTC)
            if row.state != EvidenceState.VERIFIED.value:
                reasons.append(f"{category}: {row.state}")
            elif retrieved > now or now-retrieved > max_age:
                reasons.append(f"{category}: stale or future-dated")
            elif not row.provider or not row.source_record_id:
                reasons.append(f"{category}: provenance missing")
            else: verified.append(category)
        status=GateStatus.ALLOW if not reasons else GateStatus.BLOCK
        results[player_id]=PlayerGateResult(player_id,status,tuple(verified),tuple(reasons))
    return results
