"""Policy-gated intake for manually/API supplied public NFL claims.

This module does not fetch URLs or enable crawlers. It only accepts claims
from a source explicitly enabled in the source registry.
"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import SourceClaimRow, SourceRegistryRow
from app.db.storyline_repositories import store_source_claim


class SourceIntakeRejected(ValueError):
    """Raised when a claim fails the registered-source intake policy."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def ingest_registered_claim(
    session: Session,
    *,
    category: str,
    source_key: str,
    publisher_name: str,
    **claim_fields: object,
) -> SourceClaimRow:
    """Persist a claim only when its source is enabled for the given category.

    The caller is responsible for obtaining the source material lawfully and
    supplying accurate publication/capture timestamps. This function never
    makes a network request and never infers source approval.
    """
    normalized_category = category.strip().lower()
    normalized_key = source_key.strip().lower()
    if not normalized_category or not normalized_key:
        raise SourceIntakeRejected(
            "missing_category_or_source", "A source key and intake category are required."
        )

    source = session.scalar(
        select(SourceRegistryRow).where(SourceRegistryRow.provider_key == normalized_key)
    )
    if source is None:
        raise SourceIntakeRejected("unknown_source", "The source is not registered.")
    if not source.enabled:
        raise SourceIntakeRejected(
            "source_not_approved", "The source is registered but not approved for intake."
        )

    supported = {str(value).strip().lower() for value in source.supported_categories}
    if normalized_category not in supported:
        raise SourceIntakeRejected(
            "category_not_approved",
            f"The source is not approved for the {normalized_category!r} category.",
        )
    if publisher_name.strip().casefold() != source.display_name.strip().casefold():
        raise SourceIntakeRejected(
            "publisher_mismatch",
            "Publisher identity does not match the registered source.",
        )

    metadata = claim_fields.pop("metadata_json", {})
    if not isinstance(metadata, dict):
        raise SourceIntakeRejected("invalid_metadata", "Claim metadata must be an object.")
    metadata = {**metadata, "intake_category": normalized_category}

    return store_source_claim(
        session,
        source_key=normalized_key,
        publisher_name=source.display_name,
        metadata_json=metadata,
        **claim_fields,
    )
