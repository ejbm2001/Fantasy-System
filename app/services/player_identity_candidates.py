"""Quarantined, provenance-bearing public player-ID candidates."""
from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from datetime import UTC, datetime
from collections.abc import Iterable

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import (
    NFLPlayerRow, PlayerCrosswalkRow, PlayerIdentityCandidateApprovalRow,
    PlayerIdentityCandidateBatchRow, PlayerIdentityCandidateRow,
)
from app.services.player_identity import register_player_crosswalk


def import_identity_candidates(
    session: Session,
    records: Iterable[dict[str, str]],
    *,
    retrieved_at: datetime,
    source_url: str,
    source_revision: str,
) -> dict[str, int]:
    """Create an idempotent candidate batch; no candidate becomes resolver-visible."""
    if retrieved_at.tzinfo is None or retrieved_at.utcoffset() is None:
        raise ValueError("candidate retrieval time must include a timezone")
    if not source_url.startswith("https://") or not source_revision.strip():
        raise ValueError("candidate source URL and revision are required")
    rows = list(records)
    # A source revision is part of provenance: identical rows published under
    # a new upstream revision must create a new auditable batch, while replaying
    # the same revision remains idempotent.
    canonical_rows = sorted(
        rows, key=lambda row: json.dumps(row, sort_keys=True, separators=(",", ":"))
    )
    dataset_identity = {
        "source_url": source_url,
        "source_revision": source_revision.strip(),
        "records": canonical_rows,
    }
    digest = hashlib.sha256(
        json.dumps(dataset_identity, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    existing_batch = session.scalar(select(PlayerIdentityCandidateBatchRow).where(
        PlayerIdentityCandidateBatchRow.dataset_sha256 == digest
    ))
    if existing_batch is not None:
        return {"batch_reused": 1, "records_received": existing_batch.records_received,
                "candidates_stored": session.query(PlayerIdentityCandidateRow).filter_by(
                    batch_id=existing_batch.id).count(), "crosswalks_created": 0}

    owners = defaultdict(set)
    normalized = []
    columns = {
        "sportradar": "sportradar_id", "yahoo": "yahoo_id", "espn": "espn_id",
        "sleeper": "sleeper_id", "fantasy_data": "fantasy_data_id", "pff": "pff_id",
        "pfr": "pfr_id", "mfl": "mfl_id",
    }
    for row in rows:
        gsis = str(row.get("gsis_id") or "").strip()
        canonical = f"gsis:{gsis}" if gsis else ""
        for provider, column in columns.items():
            value = str(row.get(column) or "").strip()
            if value:
                owners[(provider, value)].add(canonical)
                normalized.append((gsis, canonical, provider, value))
    ambiguous = {key for key, targets in owners.items() if len(targets) > 1}
    unique = list(dict.fromkeys(normalized))
    proposed = []
    for gsis, canonical, provider, value in unique:
        if not gsis or session.get(NFLPlayerRow, canonical) is None:
            status, reason = "rejected", "unknown_gsis_anchor"
        elif (provider, value) in ambiguous:
            status, reason = "review_required", "provider_id_reused_across_gsis"
        else:
            mapped = session.scalar(select(PlayerCrosswalkRow).where(
                PlayerCrosswalkRow.provider == provider,
                PlayerCrosswalkRow.provider_player_id == value))
            if mapped is not None and mapped.canonical_player_id == canonical:
                status, reason = "already_mapped", "exact_mapping_already_approved"
            elif mapped is not None:
                status, reason = "rejected", "conflicts_with_approved_crosswalk"
            else:
                status, reason = "safe_candidate", "exact_gsis_anchor_no_detected_collision"
        proposed.append((gsis, canonical or None, provider, value, status, reason))

    with session.begin_nested():
        batch = PlayerIdentityCandidateBatchRow(
            source_url=source_url, source_revision=source_revision,
            retrieved_at=retrieved_at.astimezone(UTC), dataset_sha256=digest,
            records_received=len(rows))
        session.add(batch)
        session.flush()
        for gsis, canonical, provider, value, status, reason in proposed:
            session.add(PlayerIdentityCandidateRow(
                batch_id=batch.id, gsis_id=gsis, canonical_player_id=canonical,
                provider=provider, provider_player_id=value, status=status, reason=reason))
    return {"batch_reused": 0, "records_received": len(rows),
            "candidates_stored": len(proposed), "crosswalks_created": 0,
            "safe_candidate_count": sum(x[4] == "safe_candidate" for x in proposed),
            "review_required_count": sum(x[4] == "review_required" for x in proposed),
            "rejected_count": sum(x[4] in {"rejected", "already_mapped"} for x in proposed)}


def approve_identity_candidate(
    session: Session, *, candidate_id: str, approved_by: str,
    approved_at: datetime, note: str,
) -> PlayerCrosswalkRow:
    """Approve one safe candidate with a separate append-only audit event."""
    if not approved_by.strip() or not note.strip():
        raise ValueError("approver and approval note are required")
    if approved_at.tzinfo is None or approved_at.utcoffset() is None:
        raise ValueError("approval time must include a timezone")
    candidate = session.get(PlayerIdentityCandidateRow, candidate_id)
    if candidate is None or candidate.status != "safe_candidate":
        raise ValueError("only safe candidates may be approved")
    if session.scalar(select(PlayerIdentityCandidateApprovalRow).where(
        PlayerIdentityCandidateApprovalRow.candidate_id == candidate_id)):
        raise ValueError("candidate already has an approval event")
    if not candidate.canonical_player_id or session.get(
        NFLPlayerRow, candidate.canonical_player_id) is None:
        raise ValueError("candidate canonical player is no longer valid")
    existing = session.scalar(select(PlayerCrosswalkRow).where(
        PlayerCrosswalkRow.provider == candidate.provider,
        PlayerCrosswalkRow.provider_player_id == candidate.provider_player_id))
    if existing is not None:
        raise ValueError("candidate conflicts with an existing approved crosswalk")
    with session.begin_nested():
        mapping = register_player_crosswalk(
            session, provider=candidate.provider,
            provider_player_id=candidate.provider_player_id,
            canonical_player_id=candidate.canonical_player_id)
        session.add(PlayerIdentityCandidateApprovalRow(
            candidate_id=candidate_id, approved_by=approved_by.strip(),
            approved_at=approved_at.astimezone(UTC), note=note.strip()))
        session.flush()
    return mapping
