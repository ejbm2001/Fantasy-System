"""Provider provenance, cross-source corroboration and reliability controls.

This is a provider-neutral validation layer. It does not fetch feeds, infer
source accuracy from popularity, or silently resolve conflicting reports.
Reliability scores are explicit configuration inputs until calibrated against
a verified historical outcome ledger.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from typing import Literal

EvidenceStatus = Literal["verified", "projected", "assumption", "unknown"]


@dataclass(frozen=True)
class ProviderProfile:
    provider_id: str
    display_name: str
    reliability: float
    independent_group: str
    enabled: bool = True

    def validate(self) -> None:
        if not self.provider_id.strip() or not self.display_name.strip():
            raise ValueError("Provider identity and display name are required.")
        if not self.independent_group.strip():
            raise ValueError("independent_group is required for corroboration checks.")
        if not 0 <= self.reliability <= 1:
            raise ValueError("Provider reliability must be between 0 and 1.")


@dataclass(frozen=True)
class ProviderObservation:
    observation_id: str
    fact_key: str
    subject_id: str
    value: str
    provider_id: str
    source_url: str
    status: EvidenceStatus
    observed_at: str
    received_at: str
    confidence: float | None = None

    def validate(self) -> None:
        required = (self.observation_id, self.fact_key, self.subject_id,
                    self.value, self.provider_id, self.source_url)
        if any(not value.strip() for value in required):
            raise ValueError("Observation identity, fact, value, provider and source are required.")
        if self.status not in ("verified", "projected", "assumption", "unknown"):
            raise ValueError("Unsupported observation status.")
        if self.confidence is not None and not 0 <= self.confidence <= 1:
            raise ValueError("Observation confidence must be between 0 and 1.")
        for timestamp in (self.observed_at, self.received_at):
            parsed = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
            if parsed.tzinfo is None:
                raise ValueError("Provider timestamps must include a timezone.")


def build_provider_reliability_report(
    profiles: tuple[ProviderProfile, ...],
    observations: tuple[ProviderObservation, ...],
    *,
    as_of: str,
    stale_after_minutes: int = 180,
    minimum_independent_sources: int = 2,
) -> dict:
    """Compare independent providers while preserving conflicts and provenance."""
    reference = datetime.fromisoformat(as_of.replace("Z", "+00:00"))
    if reference.tzinfo is None:
        raise ValueError("as_of must include a timezone.")
    if stale_after_minutes < 0 or minimum_independent_sources < 1:
        raise ValueError("Freshness and corroboration thresholds are invalid.")

    profile_map: dict[str, ProviderProfile] = {}
    for profile in profiles:
        profile.validate()
        if profile.provider_id in profile_map:
            raise ValueError("Provider IDs must be unique.")
        profile_map[profile.provider_id] = profile

    seen_ids: set[str] = set()
    grouped: dict[tuple[str, str], list[tuple[ProviderObservation, ProviderProfile]]] = {}
    rejected: list[dict] = []
    stale: list[str] = []
    future: list[str] = []
    for observation in observations:
        observation.validate()
        if observation.observation_id in seen_ids:
            rejected.append({"observation_id": observation.observation_id,
                             "reason": "duplicate_observation_id"})
            continue
        seen_ids.add(observation.observation_id)
        profile = profile_map.get(observation.provider_id)
        if profile is None or not profile.enabled:
            rejected.append({"observation_id": observation.observation_id,
                             "reason": "unknown_or_disabled_provider"})
            continue
        observed = datetime.fromisoformat(observation.observed_at.replace("Z", "+00:00"))
        age = reference - observed
        if age < timedelta(0):
            future.append(observation.observation_id)
            continue
        if age > timedelta(minutes=stale_after_minutes):
            stale.append(observation.observation_id)
            continue
        grouped.setdefault((observation.fact_key, observation.subject_id), []).append(
            (observation, profile)
        )

    facts: list[dict] = []
    conflicts: list[dict] = []
    uncorroborated: list[str] = []
    for (fact_key, subject_id), rows in sorted(grouped.items()):
        values: dict[str, list[tuple[ProviderObservation, ProviderProfile]]] = {}
        for observation, profile in rows:
            values.setdefault(observation.value, []).append((observation, profile))
        independent = {
            profile.independent_group
            for observation, profile in rows
            if observation.status == "verified"
        }
        verified_values = {
            observation.value for observation, _ in rows
            if observation.status == "verified"
        }
        conflict = len(verified_values) > 1
        if conflict:
            conflicts.append({
                "fact_key": fact_key,
                "subject_id": subject_id,
                "competing_values": sorted(verified_values),
                "observation_ids": sorted(o.observation_id for o, _ in rows
                                          if o.status == "verified"),
            })
        support = []
        for value, supporters in sorted(values.items()):
            verified_supporters = [(o, p) for o, p in supporters if o.status == "verified"]
            independent_groups = sorted({p.independent_group for _, p in verified_supporters})
            weighted = sum(p.reliability * (o.confidence if o.confidence is not None else 1.0)
                           for o, p in verified_supporters)
            support.append({
                "value": value,
                "verified_provider_ids": sorted({p.provider_id for _, p in verified_supporters}),
                "independent_groups": independent_groups,
                "independent_source_count": len(independent_groups),
                "configured_weighted_support": round(weighted, 4),
                "observation_ids": sorted(o.observation_id for o, _ in supporters),
            })
        enough = len(independent) >= minimum_independent_sources
        if not enough:
            uncorroborated.append(f"{fact_key}:{subject_id}")
        facts.append({
            "fact_key": fact_key,
            "subject_id": subject_id,
            "conflict": conflict,
            "corroborated": enough and not conflict,
            "verified_independent_source_count": len(independent),
            "support": support,
            "observations": [asdict(o) for o, _ in rows],
        })

    status = "needs_provider_review" if rejected else ("needs_conflict_resolution" if conflicts else (
        "needs_freshness_review" if stale or future else (
            "needs_corroboration" if uncorroborated else "ready_for_downstream_review"
        ))
    )
    return {
        "as_of": as_of,
        "facts": facts,
        "conflicts": conflicts,
        "uncorroborated_facts": uncorroborated,
        "stale_observation_ids": stale,
        "future_dated_observation_ids": future,
        "rejected_observations": rejected,
        "provider_profiles": [asdict(p) for p in profiles],
        "report_status": status,
        "guardrails": [
            "Only distinct configured independent_group values count as independent corroboration.",
            "Conflicting verified values remain unresolved; weighted support never silently chooses a winner.",
            "Configured reliability weights are transparent inputs, not learned accuracy claims.",
            "Unknown, projected and assumed reports do not count as verified corroboration.",
            "Stale and future-dated observations are excluded from current corroboration.",
            "Provider payloads must be authenticated, schema-validated and identity-mapped before intake.",
            "Provider evidence must remain partitioned by player, team, season, game and fantasy league where applicable.",
            "No fantasy projection or lineup action is produced by this report.",
        ],
        "limitations": [
            "No provider APIs, credentials, polling, webhooks, persistent storage or retry queues are connected.",
            "Reliability calibration requires a verified historical outcome ledger and periodic backtesting.",
        ],
    }
