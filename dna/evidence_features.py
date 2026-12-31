"""Strict point-in-time feature materialization with provenance and fail-closed gates.

This layer separates source evidence eligibility from model feature engineering.
It never converts retrieval time into an observation time and never promotes
proxy, unlicensed, untimestamped or post-cutoff evidence into strict features.
"""
from __future__ import annotations

from collections import Counter
from datetime import datetime
from math import isfinite
import re
from collections.abc import Mapping, Sequence

STRICT_TIMESTAMP_SEMANTICS = {"source_observed", "published"}
AUTHORIZED_TRUST_TIERS = {"primary_authorized", "secondary_corroboration"}
ALLOWED_SCALARS = (str, int, float, bool)


def _parse_timestamp(value: object, field: str) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} is required and must be ISO-8601")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"{field} must be ISO-8601") from exc
    if parsed.tzinfo is None:
        raise ValueError(f"{field} must include a timezone")
    return parsed


def _validate_record(record: Mapping, index: int) -> dict:
    if not isinstance(record, Mapping):
        raise ValueError(f"evidence record {index} must be a mapping")
    required = ("player_id", "feature", "value", "source", "source_sha256",
                "observed_at", "retrieved_at", "timestamp_semantics",
                "trust_tier", "license_status")
    missing = [field for field in required if field not in record or record[field] is None]
    if missing:
        raise ValueError(f"evidence record {index} missing fields: {', '.join(missing)}")
    for field in ("player_id", "feature", "source"):
        if not isinstance(record[field], str) or not record[field].strip():
            raise ValueError(f"{field} must be a non-empty string")
    value = record["value"]
    if not isinstance(value, ALLOWED_SCALARS):
        raise ValueError("feature value must be a scalar")
    if isinstance(value, float) and not isfinite(value):
        raise ValueError("numeric feature values must be finite")
    if not re.fullmatch(r"[0-9a-fA-F]{64}", str(record["source_sha256"])):
        raise ValueError("source_sha256 must be a SHA-256 hex digest")
    observed = _parse_timestamp(record["observed_at"], "observed_at")
    retrieved = _parse_timestamp(record["retrieved_at"], "retrieved_at")
    if observed > retrieved:
        raise ValueError("observed_at cannot be later than retrieved_at")
    for field in ("timestamp_semantics", "trust_tier", "license_status"):
        if not isinstance(record[field], str):
            raise ValueError(f"{field} must be a string")
    if record["timestamp_semantics"] not in STRICT_TIMESTAMP_SEMANTICS | {"proxy", "unknown"}:
        raise ValueError("unsupported timestamp_semantics")
    if record["trust_tier"] not in AUTHORIZED_TRUST_TIERS | {"unreviewed", "untrusted"}:
        raise ValueError("unsupported trust_tier")
    if record["license_status"] not in {"confirmed", "unconfirmed", "prohibited"}:
        raise ValueError("unsupported license_status")
    return {
        **dict(record),
        "observed_at": observed,
        "retrieved_at": retrieved,
        "player_id": record["player_id"].strip(),
        "feature": record["feature"].strip(),
        "source": record["source"].strip(),
    }


def materialize_point_in_time_features(
    records: Sequence[Mapping], *, cutoff: str, include_proxy: bool = False,
) -> dict:
    """Return eligible feature rows and explicit exclusion counts for a forecast cutoff."""
    cutoff_dt = _parse_timestamp(cutoff, "cutoff")
    eligible = []
    excluded: Counter[str] = Counter()
    for index, raw in enumerate(records):
        row = _validate_record(raw, index)
        if row["observed_at"] > cutoff_dt:
            excluded["observed_after_cutoff"] += 1
            continue
        if row["retrieved_at"] > cutoff_dt:
            excluded["retrieved_after_cutoff"] += 1
            continue
        if row["license_status"] != "confirmed":
            excluded["license_not_confirmed"] += 1
            continue
        if row["trust_tier"] not in AUTHORIZED_TRUST_TIERS:
            excluded["source_not_governed"] += 1
            continue
        if row["timestamp_semantics"] not in STRICT_TIMESTAMP_SEMANTICS:
            if not include_proxy:
                excluded["proxy_or_unknown_timestamp"] += 1
                continue
            evidence_status = "proxy"
        else:
            evidence_status = "verified"
        eligible.append({
            "player_id": row["player_id"],
            "feature": row["feature"],
            "value": row["value"],
            "source": row["source"],
            "source_sha256": str(row["source_sha256"]).lower(),
            "observed_at": row["observed_at"].isoformat(),
            "retrieved_at": row["retrieved_at"].isoformat(),
            "timestamp_semantics": row["timestamp_semantics"],
            "trust_tier": row["trust_tier"],
            "license_status": row["license_status"],
            "evidence_status": evidence_status,
            "available_at": max(row["observed_at"], row["retrieved_at"]).isoformat(),
        })
    eligible.sort(key=lambda row: (
        row["player_id"], row["feature"], row["observed_at"], row["source"]
    ))
    return {
        "cutoff": cutoff_dt.isoformat(),
        "eligible_count": len(eligible),
        "verified_count": sum(row["evidence_status"] == "verified" for row in eligible),
        "proxy_count": sum(row["evidence_status"] == "proxy" for row in eligible),
        "excluded_counts": dict(sorted(excluded.items())),
        "features": eligible,
        "model_consumption_allowed": bool(eligible) and all(
            row["evidence_status"] == "verified" for row in eligible
        ),
        "limitations": [
            "Eligibility proves timestamp, governance and license gates only; it does not prove source truth or predictive value.",
            "Proxy features must be evaluated in a separate ablation track and cannot enter verified-only model paths.",
            "Conflicting source values are retained as separate evidence rows; no silent last-write-wins resolution is performed.",
        ],
    }
