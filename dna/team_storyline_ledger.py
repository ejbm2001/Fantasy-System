"""Append-only persistence for point-in-time NFL team storyline assessments.

A stored assessment is evidence, not a forecast. Historical reconstructions
remain explicitly labeled and are never represented as pre-season predictions.
"""
from __future__ import annotations

import hashlib
from datetime import datetime

from .team_storyline import TeamStorylineAssessment, _parse_timestamp, build_team_storyline_report
from .warehouse import HistoricalWarehouse

PROVIDER_ID = "dna_team_storyline"
SNAPSHOT_SCHEMA_VERSION = 1


def persist_team_storyline_snapshot(
    warehouse: HistoricalWarehouse,
    assessment: TeamStorylineAssessment,
    *,
    captured_at: str,
    revision: int = 1,
) -> dict:
    """Persist one immutable team assessment in the historical warehouse.

    The same team/season/cutoff/revision is idempotent when its payload is
    unchanged. Changed content requires an explicitly incremented revision;
    the earlier snapshot is never overwritten.
    """
    if isinstance(revision, bool) or not isinstance(revision, int) or revision < 1:
        raise ValueError("revision must be a positive integer.")

    captured = _parse_timestamp(captured_at, "captured_at")
    report = build_team_storyline_report(assessment)
    cutoff = _parse_timestamp(assessment.preseason_cutoff, "preseason_cutoff")

    available_times = [
        _parse_timestamp(signal.available_at, "available_at")
        for signal in assessment.signals
        if signal.available_at is not None
    ]
    if available_times and captured < max(available_times):
        raise ValueError("Snapshot capture cannot precede the latest evidence availability time.")

    recording_mode = (
        "prospective_preseason_capture"
        if captured <= cutoff
        else "historical_reconstruction"
    )
    source_event_id = (
        f"team-storyline:{assessment.season}:{assessment.team_id}:"
        f"{assessment.preseason_cutoff}:revision:{revision}"
    )
    snapshot_id = hashlib.sha256(
        f"{PROVIDER_ID}|{source_event_id}".encode("utf-8")
    ).hexdigest()
    payload = {
        "schema_version": SNAPSHOT_SCHEMA_VERSION,
        "record_type": "preseason_team_storyline_evidence",
        "team_id": assessment.team_id,
        "team_name": assessment.team_name,
        "season": assessment.season,
        "preseason_cutoff": assessment.preseason_cutoff,
        "captured_at": captured_at,
        "recording_mode": recording_mode,
        "forecast_status": "not_created",
        "assessment": report,
    }
    digest = warehouse.append_snapshot(
        snapshot_id=snapshot_id,
        provider_id=PROVIDER_ID,
        source_event_id=source_event_id,
        retrieved_at=captured_at,
        payload=payload,
    )
    return {
        "snapshot_id": snapshot_id,
        "source_event_id": source_event_id,
        "provider_id": PROVIDER_ID,
        "captured_at": captured_at,
        "recording_mode": recording_mode,
        "payload_sha256": digest,
        "forecast_created": False,
        "assessment_status": report["assessment_status"],
    }
